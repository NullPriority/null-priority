"""CR 607, 701.72a/c and 714. A Saga links to assimilated battlefield incarnations."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..linked_exile_return_model import (
    LINKED_EXILE_RETURN_CAPABILITY,
    LINKED_EXILE_RETURN_OPERATION,
    validate_linked_ability_binding,
)
from ..replacement.immutable import FrozenMap
from . import borg_assimilation as borg
from .dependency_validators import require_exact_trigger_effects

FIELD = "linked_assimilation_chapter"
CAPABILITY = "saga.result.assimilate_linked_flicker_return"
_COMMON = (CAPABILITY, LINKED_EXILE_RETURN_CAPABILITY, "counter.producer.saga_lore",
           "state_based.saga_final_chapter", "trigger.placement.apnap")
_FIRST = (*_COMMON, "continuous.control.fixed_resolution", "counter.placement.quantity_replacement",
          "counter.producer.fixed_effect", "target.revalidate_resolution")
_LAST = (*_COMMON, "zone.change.destination_replacement", "permanent.exile.effect")
_COVERAGE = (CURRENT_ABILITY_FRAGMENT_COVERAGE, "saga_chapter_dispatch", "apnap_trigger_placement")
_PREVIOUS_LINKS = "prior_assimilation_links_v1"


def dependencies(chapter):
    if type(chapter) is not int or chapter not in (1, 3):
        raise ValueError("Expected the first or last assimilation chapter")
    return _FIRST if chapter == 1 else _LAST


def chapter_pair(face, first_line):
    if type(face) is not str or not face or type(first_line) is not int or first_line < 1:
        raise ValueError("Linked assimilation requires ordered printed chapter slots")
    return borg.pair(FIELD, face, f"{first_line}:{first_line + 2}")


def target_schema():
    from ..targets import OPPOSING_CONTROLLER_RELATION

    return {
        "zones": ["battlefield"], "categories": ["permanent"], "count": 1,
        "types_any": ["creature"], "types_none": ["artifact"], "controller_relation": OPPOSING_CONTROLLER_RELATION,
    }


def instruction(chapter, binding):
    dependencies(chapter)
    validate_linked_ability_binding(binding)
    effect = {"op": LINKED_EXILE_RETURN_OPERATION, FIELD: chapter, "binding_id": binding}
    if chapter == 1:
        effect["card"] = "$target.0"
    return effect


def node_capabilities(effects, target):
    if len(effects) != 1:
        return ()
    effect, = effects
    chapter = effect.get(FIELD)
    try:
        expected = instruction(chapter, effect.get("binding_id"))
    except ValueError:
        return ()
    if FrozenMap(effect) != FrozenMap(expected):
        return ()
    if chapter == 1:
        if (not isinstance(target, Mapping) or type(target.get("count")) is not int
                or FrozenMap(target) != FrozenMap(target_schema())):
            return ()
    elif target is not None:
        return ()
    return dependencies(chapter)


def uses_instruction(program):
    from .effect_shape_walkers import nested_effects

    return (CAPABILITY in program.capability_dependencies
            or any(FIELD in effect for effect in nested_effects((program.effects, program.handlers, program.target_schema))))


def program_dependencies(program):
    required = node_capabilities(program.effects, program.target_schema)
    if not required:
        raise ValueError("Linked assimilation needs one original chapter instruction")
    chapter = program.effects[0][FIELD]
    face = program.provenance.get("face_id")
    span = program.provenance.get("source_span")
    if (not isinstance(span, Mapping) or type(span.get("line")) is not int
            or program.ability_id != f"trigger:{face}:n{span['line']}"
            or program.provenance.get("template_id") != f"ordinary-saga-chapter-{chapter}-v1"
            or program.provenance.get("granted_only") or program.event_condition is not None):
        raise ValueError("Assimilation requires an original printed Saga chapter")
    binding = chapter_pair(face, span["line"] - chapter + 1)
    require_exact_trigger_effects(
        program, f"saga.chapter.{chapter}", None, (instruction(chapter, binding),),
        "Assimilation lost its original chapter binding", required_coverage=_COVERAGE,
        target_schema=target_schema() if chapter == 1 else None,
    )
    return required


def validate_chapter_group(abilities):
    """The linked endpoints and intervening ordinary trigger share one printed source."""
    abilities = tuple(abilities)
    pairs = {}
    for program in abilities:
        if not uses_instruction(program):
            continue
        if not set(program_dependencies(program)).issubset(program.capability_dependencies):
            raise ValueError("Missing linked assimilation dependency")
        effect, = program.effects
        key = (program.oracle_id, program.provenance["face_id"], effect["binding_id"])
        pairs.setdefault(key, []).append(program)
    for (oracle_id, face, _), endpoints in pairs.items():
        if sorted(p.effects[0][FIELD] for p in endpoints) != [1, 3]:
            raise ValueError("Linked assimilation needs exactly one matching first and third chapter on the same face")
        first, last = sorted(endpoints, key=lambda p: p.effects[0][FIELD])
        line = first.provenance["source_span"]["line"] + 1
        middle = [p for p in abilities if p.oracle_id == oracle_id and p.provenance.get("face_id") == face
                  and p.event == "saga.chapter.2"]
        if len(middle) != 1:
            raise ValueError("Linked assimilation requires its intervening second chapter")
        second, = middle
        span = second.provenance.get("source_span")
        if (not isinstance(span, Mapping) or type(span.get("line")) is not int or span["line"] != line
                or second.ability_id != f"trigger:{face}:n{line}"
                or second.provenance.get("template_id") != "ordinary-saga-chapter-2-v1"
                or second.provenance.get("granted_only") or not second.effects
                or second.active_zone != "battlefield" or not set(_COVERAGE) <= set(second.coverage)):
            raise ValueError("Linked assimilation lost the original second chapter")
        for field in ("source_oracle_hash", "source_rulings_hash", "semantic_hash"):
            expected = first.provenance.get(field)
            if not expected or any(p.provenance.get(field) != expected for p in (second, last)):
                raise ValueError("Linked assimilation chapters must share one printed source")


def validate_bound_instruction(effect):
    chapter = effect.get(FIELD)
    expected = instruction(chapter, effect.get("binding_id"))
    if chapter == 1:
        card = effect.get("card")
        if type(card) is not str or not card or card.startswith("$"):
            raise ValueError("Assimilation requires one bound permanent")
        expected["card"] = card
    literal = {key: value for key, value in effect.items() if key not in {"_runtime_source", "_replacement_selections"}}
    if FrozenMap(literal) != FrozenMap(expected):
        raise ValueError("Linked assimilation instruction changed")


def _resolving_link(host, item, actor, effect):
    validate_bound_instruction(effect)
    chapter = effect[FIELD]
    context = item.context
    copied = item.kind == "triggered_ability_copy" and type(context.get("copied_from_stack")) is str
    if (item.kind != "triggered_ability" and not (copied and context["copied_from_stack"])
            or item.controller != actor or actor not in host.active_seats
            or context.get("currently_resolving") is not True
            or context.get("event") != f"saga.chapter.{chapter}"
            or type(context.get("chapter")) is not int or context["chapter"] != chapter):
        raise ValueError("Linked assimilation requires its own resolving chapter")
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or tuple(program.effects) != (instruction(chapter, effect["binding_id"]),)):
        raise ValueError("Linked assimilation lost the resolving program")
    siblings = host.semantics.programs_for_oracle(program.oracle_id)
    validate_chapter_group(siblings)
    if program not in siblings or any(
        not host.semantic_program_is_current_trusted(p) for p in siblings
        if p.provenance.get("face_id") == program.provenance["face_id"]
        and p.event in {"saga.chapter.1", "saga.chapter.2", "saga.chapter.3"}
    ):
        raise ValueError("Linked assimilation lost a trusted sibling")
    if (chapter == 1 and (context.get("targets_revalidated") is not True or tuple(item.targets) != (effect["card"],))
            or chapter == 3 and item.targets):
        raise ValueError("Linked assimilation lost its legal target set")
    source = ContinuousObjectIdentity(item.source_object_id, context.get("source_logical_object_id"))
    return borg.AssimilationLink(source, effect["binding_id"])


def _assimilate(host, item, effect, link, actor, reason):
    card = host._resolve_object(actor, effect["card"], zones={"battlefield"})
    # A second assimilation can overwrite the original single-receipt annotation.
    # Retain displaced receipts only for this same battlefield incarnation.
    prior = card.annotations.get(borg._ASSIMILATION_LINK)
    ref = borg.assimilate_permanent(
        host, actor, card.ref, source_ref=item.ref, link=link, reason=reason,
        replacement_selections=tuple(effect.get("_replacement_selections") or ()),
    )
    if not ref:
        return []
    if card not in link.current(host.state):
        raise GameRuleError("Assimilation did not commit its battlefield link")
    if prior is not None and prior != link._receipt(card):
        prior_links = card.annotations.setdefault(_PREVIOUS_LINKS, [])
        if prior not in prior_links:
            prior_links.append(prior)
    return [ref]


def _linked_subjects(state, link):
    current = {card.object_id: card for card in link.current(state)}
    for object_id, card in state.cards.items():
        if (object_id == card.object_id and card.zone == "battlefield" and not card.phased_out
                and _PREVIOUS_LINKS in card.annotations and link._receipt(card) in card.annotations[_PREVIOUS_LINKS]):
            current[object_id] = card
    return tuple(sorted(current.values(), key=lambda card: (card.ref, card.object_id)))


def resolve_chapter(host, item, effect, *, actor, reason):
    from ..linked_exile_return import exile_and_return_linked_permanents

    try:
        link = _resolving_link(host, item, actor, effect)
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    if effect[FIELD] == 1:
        return _assimilate(host, item, effect, link, actor, reason)
    return exile_and_return_linked_permanents(
        host, item, effect, _linked_subjects(host.state, link), actor=actor, reason=reason,
    )
