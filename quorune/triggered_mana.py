from __future__ import annotations

"""Discover and apply mana triggers at the production boundary."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from .ability_fragments import static_component_keys
from .all_player_turn_rule_model import ResolvedTurnLandManaTrigger
from .attachments import attached_object_identity
from .characteristic_read_frames import characteristic_read_method, read_characteristic_fields
from .errors import GameRuleError
from .fixed_mana_abilities import MANA_KEYS, FixedManaMode
from .mana_source_counter_payment_model import LAND_MANA_TAP_VERSION, LAND_MANA_TAP_VERSION_FIELD
from .native_rules import native as _quorune_rules_native
from .triggered_mana_model import (
    CHOSEN_TRIGGERED_MANA_CAPABILITY,
    FIXED_TRIGGERED_MANA_CAPABILITY,
    FIXED_TRIGGERED_MANA_EVENT,
    LAND_MANA_TAP_EVENT,
    LAND_CREATURE_MANA_SUBJECT,
    MANA_LAND_SUBTYPES,
    NONLAND_MANA_SUBJECT,
    SOURCE_CHOSEN_TRIGGERED_MANA_CAPABILITY,
    SOURCE_MANA_TAP_EVENT,
    TRIGGERED_MANA_OPTION_FIELD,
    FixedTriggeredManaSpec,
    TriggeredManaChoice,
    TriggeredManaOption,
    fixed_triggered_mana_spec,
)
from .util import normalize_mana_bundle


# CR 605.1b: Trigger events caused by the activation or resolution of an
# activated mana ability or by mana being added to a player's mana pool.
TRIGGERED_MANA_EVENTS = frozenset({
    FIXED_TRIGGERED_MANA_EVENT,
    LAND_MANA_TAP_EVENT,
    SOURCE_MANA_TAP_EVENT,
})

_MANA_PRODUCING_OPS = frozenset({
    "mana",
    "add_mana",
})


@dataclass(frozen=True, slots=True)
class TriggeredManaClassification:
    """Typed CR 605.1b classification for one triggered ability program."""

    is_mana_ability: bool
    reason: str
    event: str
    has_target: bool
    produces_mana: bool
    output_kind: str | None = None


def _program_mana_output_kind(program: Any) -> str | None:
    try:
        spec = fixed_triggered_mana_spec(program)
    except (TypeError, ValueError, AttributeError):
        spec = None
    if spec is not None:
        if spec.capability == SOURCE_CHOSEN_TRIGGERED_MANA_CAPABILITY:
            return "source_chosen_color"
        if spec.capability == CHOSEN_TRIGGERED_MANA_CAPABILITY:
            return "chosen_output"
        if spec.capability == FIXED_TRIGGERED_MANA_CAPABILITY:
            return "fixed_output"
        return "triggered_mana"
    effects = getattr(program, "effects", ()) or ()
    if any(isinstance(effect, Mapping) and effect.get("op") in _MANA_PRODUCING_OPS for effect in effects):
        return "effect_mana"
    return None


def classify_triggered_mana_ability(program: Any) -> TriggeredManaClassification:
    """Classify whether a semantic program satisfies all three CR 605.1b criteria.

    1. It doesn't require a target (target_schema is None).
    2. It triggers from the activation/resolution of an activated mana ability
       or from mana being added to a player's mana pool.
    3. It could add mana to a player's mana pool when it resolves.
    """
    event = str(getattr(program, "event", "") or "")
    has_target = getattr(program, "target_schema", None) is not None
    output_kind = _program_mana_output_kind(program)
    produces_mana = output_kind is not None
    if has_target:
        return TriggeredManaClassification(False, "requires_target", event, True, produces_mana, output_kind)
    if event not in TRIGGERED_MANA_EVENTS:
        return TriggeredManaClassification(False, "non_mana_trigger_event", event, False, produces_mana, output_kind)
    if not produces_mana:
        return TriggeredManaClassification(False, "does_not_add_mana", event, False, False, None)
    return TriggeredManaClassification(True, "cr_605_1b_triggered_mana", event, False, True, output_kind)


def is_triggered_mana_ability(program: Any) -> bool:
    """Return True iff the semantic program is a triggered mana ability under CR 605.1b."""
    return classify_triggered_mana_ability(program).is_mana_ability


@dataclass(frozen=True, slots=True)
class TapManaSource:
    object_id: str
    logical_object_id: str
    ref: str
    types: frozenset[str]
    subtypes: frozenset[str]
    supertypes: frozenset[str]
    paid_tap: bool = True


@dataclass(frozen=True, slots=True)
class TriggeredManaOutput:
    provider_id: str
    provider_ref: str
    bundle: FixedManaMode
    snow: bool
    modifier_id: str | None = None
    needs_choice: bool = False
    treasure: bool = False

    # The trigger source may belong to another player. A legacy turn
    # effect has no recorded controller and must not imply the recipient.
    controller: str | None = None
    producer_identity: tuple[str, str] | None = None

    def survives(self, departed: frozenset[str]) -> bool:
        return self.provider_id not in departed and self.modifier_id not in departed


@dataclass(frozen=True, slots=True)
class _ManaProvider:
    controller: str
    spec: FixedTriggeredManaSpec
    provider_id: str
    provider_ref: str
    snow: bool
    modifier_id: str | None
    attachment: tuple[str, str] | None
    chosen_color: str | None = None
    treasure: bool = False

    producer_identity: tuple[str, str] | None = None

    def options(self, base: Mapping[str, int]) -> tuple[TriggeredManaOutput, ...]:
        result = self.spec.output
        if self.chosen_color is not None:
            options = (FixedManaMode.from_bundle({self.chosen_color: result.amount}),)
        else:
            options = result.options(base) if isinstance(result, TriggeredManaChoice) else (result,)
        return tuple(TriggeredManaOutput(self.provider_id, self.provider_ref, output,
                                        self.snow, self.modifier_id, len(options) > 1, self.treasure,
                                        controller=self.controller or None,
                                        producer_identity=self.producer_identity) for output in options)


def tap_mana_source(host: Any, card: Any, *, tap_source: bool) -> TapManaSource | None:
    if not tap_source or card.zone != "battlefield" or card.phased_out:
        return None
    from .semantic_runtime.mana_spending import has_tap_mana_multiplier_program

    if (not host.semantics.programs_for_event(FIXED_TRIGGERED_MANA_EVENT)
            and not has_tap_mana_multiplier_program(host)
            and not _observes_mana_taps(host, LAND_MANA_TAP_EVENT)
            and not _observes_mana_taps(host, SOURCE_MANA_TAP_EVENT)
            and not any(isinstance(effect, ResolvedTurnLandManaTrigger)
                        for effect in getattr(host.state, "continuous_effects", None) or ())):
        return None
    types, subtypes, supertypes = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    return TapManaSource(card.object_id, card.logical_object_id, card.ref,
                         frozenset(types), frozenset(subtypes), frozenset(supertypes))


def ability_mana_source(host, card, *, tap_source):
    """Preserve the producer even for abilities that do not cost a tap."""
    if not tap_source and not host.semantics.programs_for_event(FIXED_TRIGGERED_MANA_EVENT):
        return None
    snapshot = tap_mana_source(host, card, tap_source=True)
    if tap_source or snapshot is None:
        return snapshot
    return replace(snapshot, paid_tap=False)


def land_ability_origin(host, source):
    """Remember the original incarnation before payment can consume it."""
    if not host.semantics.programs_for_event(FIXED_TRIGGERED_MANA_EVENT):
        return {}
    data = host._effective_card_data(source)
    types, _, _ = host._type_parts(str(data.get("type_line") or ""))
    return {"mana_origin_identity": source.logical_object_id, "mana_origin_land": "land" in types}


def queue_resolution_mana(host, seat, bundle):
    """Ordinary land abilities resolve on the stack. Their observers do too."""
    from .model import StackItem
    from .trigger_processing import enqueue_trigger_batch

    stack = getattr(host.state, "stack", ())
    if not stack or not any(bundle.values()):
        return
    item = stack[-1]
    if item.kind not in {"activated_ability", "activated_ability_copy",
                         "triggered_ability", "triggered_ability_copy"}:
        return
    context = item.context
    identity = context.get("mana_origin_identity")
    if not identity or context.get("currently_resolving") is not True:
        return
    source = host.state.cards.get(item.source_object_id)
    if source is None:
        return
    if source.logical_object_id == identity:
        if not land_ability_origin(host, source).get("mana_origin_land"):
            return
    elif context.get("mana_origin_land") is not True:
        return
    producer = TapManaSource(source.object_id, identity, source.ref, frozenset({"land"}),
                             frozenset(), frozenset(), paid_tap=False)
    pending = []
    for provider in fixed_mana_providers(host):
        if not _matching_outputs((provider,), producer, seat, bundle):
            continue
        card = host.state.cards[provider.provider_id]
        ref = host._next_ref("S")
        pending.append(StackItem(
            stack_id=host._stable_runtime_id("stack", ref), ref=ref, kind="triggered_ability",
            controller=seat, label=f"{card.ref} — Add {provider.chosen_color}",
            source_object_id=card.object_id, semantic_key="builtin:land-ability-mana",
            visibility=list(host.seats),
            context={"event": "mana.land_ability", "source_logical_object_id": card.logical_object_id,
                     **land_ability_origin(host, card),
                     "dynamic_effects": [{"op": "mana", "player": "$controller", "amount": 1,
                                          "source": card.ref, "color": provider.chosen_color}]},
        ))
    if pending:
        enqueue_trigger_batch(host, pending)


def _observes_mana_taps(host, event):
    return (getattr(host.state, LAND_MANA_TAP_VERSION_FIELD, None) == LAND_MANA_TAP_VERSION
            and bool(host.semantics.programs_for_event(event)))


def _observes_artifact_mana_taps(host):
    from .rules.artifact_mana_tap_control import MECHANIC

    return any(MECHANIC in program.coverage and host.semantic_program_is_current_trusted(program)
               for program in host.semantics.programs_for_event(SOURCE_MANA_TAP_EVENT))


def _positive_production(bundle: Mapping[str, int]) -> bool:
    """Only a real, well-formed production event can fund a tap bonus."""
    return any(bundle.values()) and all(
        symbol in MANA_KEYS and type(count) is int and count >= 0
        for symbol, count in bundle.items()
    )


def queue_mana_tap_triggers(host, actor, source, bundle):
    """Stage ordinary triggers after a successful source tap produces mana."""
    if source is None or not source.paid_tap:
        return
    observes_source = _observes_mana_taps(host, SOURCE_MANA_TAP_EVENT)
    observes_land = _observes_mana_taps(host, LAND_MANA_TAP_EVENT)
    produced = _positive_production(bundle)
    artifact_observed = observes_source and "artifact" in source.types and _observes_artifact_mana_taps(host)
    if not produced and not artifact_observed:
        return
    if not (observes_source or observes_land):
        return
    current = host.state.cards.get(source.object_id)
    same_source = (current is not None and current.zone == "battlefield"
                   and current.logical_object_id == source.logical_object_id)
    context = {"player": actor, "card": source.ref, "card_object_identity": source.logical_object_id}
    legacy_source_tap = produced and same_source and not current.phased_out
    if artifact_observed:
        from .rules.artifact_mana_tap_control import ARTIFACT_TAP_FACT, ARTIFACT_TAP_ONLY, MANA_SOURCE_OBJECT_ID

        host._dispatch_semantic_event(SOURCE_MANA_TAP_EVENT, {
            **context, ARTIFACT_TAP_FACT: True, MANA_SOURCE_OBJECT_ID: source.object_id,
            **({ARTIFACT_TAP_ONLY: True} if not legacy_source_tap else {}),
        })
    elif observes_source and legacy_source_tap:
        host._dispatch_semantic_event(SOURCE_MANA_TAP_EVENT, context)
    if not observes_land or not produced:
        return
    types, subtypes, supertypes = source.types, source.subtypes, source.supertypes
    if same_source:
        data = host._effective_card_data(current)
        types, subtypes, supertypes = host._type_parts(str(data.get("type_line") or ""))
    if "land" in types:
        from .rules.land_mana_tap_triggers import COVERAGE, land_tap_off_turn

        # Snapshot public occurrence facts only for registered observers.
        observers = host.semantics.programs_for_event(LAND_MANA_TAP_EVENT)
        if any(COVERAGE in program.coverage for program in observers):
            context.update(land_island="island" in subtypes, land_mountain="mountain" in subtypes)
            if any("off_turn_destroy" in program.coverage for program in observers):
                context["land_tap_off_turn"] = land_tap_off_turn(host.state, actor)
        host._dispatch_semantic_event(LAND_MANA_TAP_EVENT, {
            **context, "types": ["land"], "land_basic": "basic" in supertypes,
        })


def resolved_turn_mana_providers(host):
    providers = []
    for effect in getattr(host.state, "continuous_effects", None) or ():
        if isinstance(effect, ResolvedTurnLandManaTrigger):
            output = FixedManaMode.from_bundle({effect.spec.symbol: 1})
            spec = FixedTriggeredManaSpec("any", effect.spec.land_subtype, output)
            providers.append(_ManaProvider(effect.controller or "", spec, effect.effect_id, effect.source_id, effect.snow, None, None))
    return tuple(providers)


@characteristic_read_method
def fixed_mana_providers(host: Any) -> tuple[_ManaProvider, ...]:
    from .trigger_discovery import applicable_trigger_multipliers
    from .rules.chosen_color_target_shapes import current_linked_entry_color
    from .spell_mana_counts import is_treasure_mana_source

    programs = {
        program.key: fixed_triggered_mana_spec(program)
        for program in host.semantics.programs_for_event(FIXED_TRIGGERED_MANA_EVENT)
        if host.semantic_program_is_current_trusted(program)
    }
    temporary = resolved_turn_mana_providers(host)
    if not programs:
        return temporary
    result = list(temporary)
    sources = sorted(host._semantic_event_sources(zones={"battlefield"}),
                     key=lambda card: (card.zone_timestamp, card.object_id))
    for source in sources:
        if source.phased_out:
            continue
        fragments = read_characteristic_fields(host, source, ("ability_fragments",)).get("ability_fragments", ())
        specs = tuple((key, programs[key]) for key in static_component_keys(fragments) if key in programs)
        if not specs:
            continue
        data = host._effective_card_data(source)
        multipliers = applicable_trigger_multipliers(host, source=source, controller=source.controller,
            event=FIXED_TRIGGERED_MANA_EVENT, context={}, participation_sources=sources, ability_characteristics=data)
        types, subtypes, supertypes = host._type_parts(str(data.get("type_line") or ""))
        snow = "snow" in supertypes
        treasure = is_treasure_mana_source(host.state, types, subtypes)
        for key, spec in specs:
            color = None
            if spec.capability == SOURCE_CHOSEN_TRIGGERED_MANA_CAPABILITY:
                color = current_linked_entry_color(source, program_key=key)
                if color is None:
                    continue
            if spec.requires_monarch and host.state.monarch != source.controller:
                continue
            identity = attached_object_identity(host.state.cards, source) if spec.scope == "attached" else None
            if spec.scope == "attached" and identity is None:
                continue
            attachment = (identity.object_id, identity.logical_object_id) if identity is not None else None
            for modifier in (None, *(entry.source_object_id for entry in multipliers)):
                result.append(_ManaProvider(source.controller, spec, source.object_id, source.ref, snow, modifier,
                                            attachment, color, treasure,
                                            (source.object_id, source.logical_object_id)))
    return tuple(result)


def _subject_matches(spec: FixedTriggeredManaSpec, source: TapManaSource) -> bool:
    if not source.paid_tap and not (
        spec.scope == "controller" and spec.subject == "land"
        and spec.capability == SOURCE_CHOSEN_TRIGGERED_MANA_CAPABILITY
    ):
        return False
    if spec.subject == LAND_CREATURE_MANA_SUBJECT:
        return "land" in source.types and "creature" in source.types
    if spec.subject == NONLAND_MANA_SUBJECT:
        return _quorune_rules_native.is_nonland_mana_permanent(source.types)
    if spec.basic_only and "basic" not in source.supertypes:
        return False
    if spec.subtypes_any and source.subtypes.isdisjoint(spec.subtypes_any):
        return False
    if spec.subject in MANA_LAND_SUBTYPES:
        return "land" in source.types and spec.subject in source.subtypes
    return spec.subject == "permanent" or spec.subject in source.types


@dataclass(frozen=True, slots=True)
class ManaProduction:
    """A pool addition need not have a tapped permanent as its cause."""
    actor: str
    bundle: Mapping[str, int]
    tap: TapManaSource | None = None

    captured: tuple[str, str] | None = None

    @property
    def producer_identity(self) -> tuple[str, str] | None:
        if self.tap is None:
            return self.captured
        return self.tap.object_id, self.tap.logical_object_id

    def __post_init__(self):
        if self.captured is not None and (
            type(self.captured) is not tuple or len(self.captured) != 2
            or any(type(part) is not str or not part.strip() for part in self.captured)
            or self.captured != self.producer_identity
        ):
            raise GameRuleError("Invalid or conflicting mana producer incarnation")

    def credit(self, state, *, source_ref=None, **properties):
        from .mana_provenance import add_mana
        from .printed_mana_cost_model import records_mana_origins

        ref = source_ref if records_mana_origins(state) else None
        add_mana(state.players[self.actor], self.bundle, source_ref=ref,
                 producer_identity=self.producer_identity if ref is not None else None,
                 **properties)

    def outputs(self, providers, *, source_departs=False):
        # All current FixedTriggeredManaSpec descriptors are explicitly
        # mana.tap.production. Never infer a tap just from a producer ref.
        if self.producer_identity is None or not _positive_production(self.bundle):
            return ()
        from .object_query import ObjectDescription, ObjectQuerySpec
        captured = ObjectDescription.for_source(ObjectQuerySpec(), self).source
        if self.tap is None:
            return ()
        return _tap_outputs(providers, self.tap, self.actor, self.bundle,
                            incarnation=(captured.object_id, captured.logical_object_id),
                            source_departs=source_departs)


def _matching_outputs(providers: Sequence[_ManaProvider], source: TapManaSource | None,
                      actor: str, bundle: Mapping[str, int], *, source_departs: bool = False) -> tuple[tuple[TriggeredManaOutput, ...], ...]:
    return ManaProduction(actor, bundle, source).outputs(providers, source_departs=source_departs)


def _tap_outputs(providers, source, actor, bundle, *, incarnation, source_departs):
    return tuple(provider.options(bundle) for provider in providers
        if (provider.spec.scope != "controller" or provider.controller == actor)
        and (provider.attachment is None or provider.attachment == incarnation)
        and (not source_departs or (source.object_id not in (provider.provider_id, provider.modifier_id) and provider.attachment is None))
        and (provider.spec.produced_color is None or bundle.get(provider.spec.produced_color, 0) > 0)
        and (provider.chosen_color is None or provider.attachment is not None or bundle.get(provider.chosen_color, 0) > 0)
        and _subject_matches(provider.spec, source))


def _funding_group(output, departures):
    dependent = tuple(sorted(departures.intersection((output.provider_id, output.modifier_id))))
    return output.snow, dependent, output.treasure


def _funding_signature(outputs: tuple[TriggeredManaOutput, ...], departures: frozenset[str]) -> tuple:
    lots = {}
    for output in outputs:
        key = _funding_group(output, departures)
        pool = lots.setdefault(key, normalize_mana_bundle(None))
        for color, amount in output.bundle.bundle.items():
            pool[color] += amount
    return tuple((key, tuple(pool.values())) for key, pool in sorted(lots.items()))


def _prepared_output_variants(rows, departures):
    if len(rows) < 2:
        return None
    groups = {}
    prepared = []
    for options in rows:
        row = []
        for output in options:
            if type(output) is not TriggeredManaOutput or type(output.bundle) is not FixedManaMode:
                return None
            group = groups.setdefault(_funding_group(output, departures), len(groups))
            row.append((group, tuple(output.bundle.bundle.values())))
        prepared.append(row)
    try:
        positions = _quorune_rules_native.triggered_mana_choices(prepared)
    except OverflowError:
        return None
    if positions is None:
        return None
    return tuple(tuple(options[index] for options, index in zip(rows, path, strict=True)) for path in positions)


def _output_variants(rows: tuple[tuple[TriggeredManaOutput, ...], ...], departures: frozenset[str]) -> tuple:
    if all(len(options) == 1 for options in rows):
        return (tuple(options[0] for options in rows),)
    native = _prepared_output_variants(rows, departures)
    if native is not None:
        return native
    variants = ((),)
    for options in rows:
        combined = {}
        for prefix in variants:
            for output in options:
                result = (*prefix, output)
                combined.setdefault(_funding_signature(result, departures), result)
        variants = tuple(combined.values())
    return variants


def modes_with_triggered_mana(host: Any, actor: str, card: Any, modes: tuple, providers: Sequence[_ManaProvider],
                              *, departures: frozenset[str] = frozenset()) -> tuple:
    if not providers:
        return modes
    snapshot = ability_mana_source(host, card, tap_source=True)
    result = []
    for mode in modes:
        source = snapshot if mode.tap_source or snapshot is None else replace(snapshot, paid_tap=False)
        rows = _matching_outputs(providers, source, actor,
                                 mode.production_output(departures), source_departs=mode.consumes_source)
        result.extend(replace(mode, triggered_mana=outputs) for outputs in _output_variants(rows, departures))
    return tuple(result)


def triggered_mana_selection(base: Mapping[str, int], outputs: Sequence[TriggeredManaOutput], *, always: bool = False) -> str | None:
    choices = tuple(output.bundle for output in outputs if output.needs_choice)
    return TriggeredManaOption(FixedManaMode.from_bundle(base), choices).encode() if choices or always else None


def decode_triggered_mana_selection(value: Any) -> TriggeredManaOption:
    try:
        return TriggeredManaOption.decode(value)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc


def triggered_mana_base_response(response: Mapping[str, Any]) -> Mapping[str, Any]:
    selection = response.get(TRIGGERED_MANA_OPTION_FIELD)
    if selection is None:
        return response
    base = decode_triggered_mana_selection(selection).base.bundle
    from .mana_ability_runtime import declared_production
    if response.get("mana_choice") or ("mana_output" in response
                                      and declared_production(response["mana_output"]) != base):
        raise GameRuleError("The selected triggered mana option already binds its base output")
    return {**response, "mana_output": base}


def triggered_mana_offer_schema(host: Any, actor: str, source: Any, ability: Any) -> dict[str, Any] | None:
    if not ability.tap_source or not any(CHOSEN_TRIGGERED_MANA_CAPABILITY in program.capability_dependencies
            for program in host.semantics.programs_for_event(FIXED_TRIGGERED_MANA_EVENT)):
        return None
    modes = modes_with_triggered_mana(host, actor, source, host._mana_modes_for_ability(actor, source, ability), fixed_mana_providers(host))
    if not any(output.needs_choice for mode in modes for output in mode.triggered_mana):
        return None
    labels = {}
    for mode in modes:
        if not _positive_production(mode.bundle):
            continue
        token = triggered_mana_selection(mode.bundle, mode.triggered_mana, always=True)
        labels[token] = triggered_mana_mode_label(mode)
    return {"label": "Choose mana output", "legal_values": list(labels), "option_labels": labels}


def _mana_symbols(bundle: Mapping[str, int]) -> str:
    return "".join(f"{{{color}}}" * count for color, count in bundle.items())


def triggered_mana_mode_label(mode) -> str:
    label = "Add " + _mana_symbols(mode.bundle)
    for output in mode.triggered_mana:
        label += f", then {_mana_symbols(output.bundle.bundle)} from {output.provider_ref}"
        if output.snow:
            label += " (snow source)"
    return label


def _selected_outputs(rows, bundle, raw_selection):
    choices = ()
    if raw_selection is not None:
        option = decode_triggered_mana_selection(raw_selection)
        from .mana_ability_runtime import declared_production
        if option.base.bundle != declared_production(bundle):
            raise GameRuleError("The triggered mana option does not match the actual base output")
        choices = option.choices
    result = []
    index = 0
    for options in rows:
        if len(options) == 1:
            result.append(options[0])
            continue
        if index >= len(choices):
            raise GameRuleError("Choose an output for each triggered mana ability")
        chosen = next((output for output in options if output.bundle == choices[index]), None)
        if chosen is None:
            raise GameRuleError("The selected triggered mana output is unavailable")
        result.append(chosen)
        index += 1
    if index != len(choices):
        raise GameRuleError("The triggered mana selection includes extra outputs")
    return result


def commit_triggered_mana(host: Any, actor: str, source: TapManaSource | None, bundle: Mapping[str, int], *, selection=None, captured=None, base_bundle=None) -> bool:
    event = ManaProduction(actor, bundle, source, captured)
    providers = fixed_mana_providers(host) if source is not None and _positive_production(bundle) else ()
    rows = event.outputs(providers)
    if selection is not None and (source is None or not _positive_production(bundle)):
        raise GameRuleError("Triggered mana options require positive own-tap production")
    # The option encodes the declared arm. Its bonus choices must still
    # match the actual event after every replacement has been applied.
    outputs = _selected_outputs(rows, bundle if base_bundle is None else base_bundle, selection)
    for output in outputs:
        mana = output.bundle.bundle
        host._add_mana_to_pool(actor, mana, snow_source=output.snow, source_ref=output.provider_ref,
                              **({"producer_identity": output.producer_identity} if output.producer_identity else {}),
                              **({"treasure_source": True} if output.treasure else {}))
        host._log(output.controller or actor, "mana.triggered",
                  f"{output.provider_ref} added mana for {actor} after {source.ref} produced mana.",
                  {"source": output.provider_ref, "producer": source.ref,
                   **({"recipient": actor} if output.controller and output.controller != actor else {}),
                   "bundle": {color: amount for color, amount in mana.items() if amount}},
                  importance=0, changed_players=[actor])
    return bool(outputs)
