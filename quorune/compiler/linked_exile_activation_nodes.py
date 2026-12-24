"""Pair a source's public graveyard exile with its Food activation grant."""

from dataclasses import dataclass, replace
from hashlib import sha256

from ..linked_exile_activation_model import (
    LINKED_EXILE_ACTIVATION_EVENT, LINKED_SELF_ACTIVATION_CAPABILITY, LINKED_SELF_ACTIVATION_FIELD,
    grant_descriptor, self_grant_descriptor,
)
from ..linked_exile_return_model import LINKED_ABILITY_BINDING_PREFIX
from ..rules.linked_exile_activations import (
    LINKED_ACTIVATION_TRIGGER_DEPENDENCIES, graveyard_exile_and_food_effects, is_graveyard_exile_and_food_trigger,
    self_linked_activation_scope,
)
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from ..semantic_runtime.linked_exile_activations import LinkedExileActivatedGrantHandler
from .dependency_gate import explicit_capabilities_gate


_TRIGGER = "exile up to one target card from a graveyard and create a food token."
_STATIC = "foods you control have all activated abilities of all creature cards exiled with "
_SELF_STATIC = " has all activated abilities of all creature cards exiled with "


def _normalized(text):
    return " ".join(text.replace("’", "'").casefold().split())


def _source_matches(sources, text):
    return source_self_permanent_type(text) in {"creature", "permanent"} or sources.matches(text)


def _food_nodes(face, material_line_for):
    sources = SourceReferenceSpec(_normalized(face.face_name))
    triggers = []
    for node in face.nodes:
        text = _normalized(material_line_for(node.text))
        lead, separator, body = text.rpartition(", ")
        if (node.kind == "triggered_ability" and node.exact and separator and body == _TRIGGER
                and lead.startswith("whenever ") and lead.endswith(" enters or attacks")
                and _source_matches(sources, lead.removeprefix("whenever ").removesuffix(" enters or attacks"))
                and is_graveyard_exile_and_food_trigger(node, event_condition=node.event_condition)
                and node.effects == graveyard_exile_and_food_effects()):
            triggers.append(node)
    return triggers


def _printed_grant(node, material_line_for, sources, *, linked_sources=()):
    if node.kind != "static_ability" or node.exact or node.effects or node.handlers:
        return None
    text = _normalized(material_line_for(node.text))
    # Only unconditional grants back to the printed source preserve origin.
    depth = 0
    while True:
        subject, _, body = text.partition(" has ")
        if not body.startswith(('"', '\u201c')):
            break
        close = '"' if body[0] == '"' else '\u201d'
        if not _source_matches(sources, subject) or not body.removesuffix(".").endswith(close):
            return None
        text = body.removesuffix(".")[1:-1]
        depth += 1
    # A quoted sibling cannot become part of an object name through
    # punctuation normalization. Only fully consumed wrappers are valid.
    if any(char in text for char in ('"', "\u201c", "\u201d")):
        return None

    def matches_link(name):
        return _source_matches(sources, name) or any(other.matches(name) for other in linked_sources)

    if (text.startswith(_STATIC) and text.endswith(".")
            and matches_link(text.removeprefix(_STATIC).removesuffix("."))):
        return True, depth
    source, separator, linked = text.partition(_SELF_STATIC)
    if (separator and linked.endswith(".") and _source_matches(sources, source)
            and (linked == "it." or matches_link(linked.removesuffix(".")))):
        return False, depth
    return None


@dataclass(frozen=True, slots=True)
class _PrintedReader:
    face_id: str
    line: int
    food: bool
    depth: int


@dataclass(frozen=True, slots=True)
class _PrintedExileLinks:
    face_name: str
    face_id: str
    producer_line: int
    readers: tuple[_PrintedReader, ...]

    @property
    def binding(self):
        seed = f"{self.face_name}:{self.face_id}:{self.producer_line}"
        if (len({r.food for r in self.readers}) == len(self.readers)
                and all(r.face_id == self.face_id and not r.depth for r in self.readers)):
            # Preserve existing Food, self and mixed replay keys.
            for reader in sorted(self.readers, key=lambda r: not r.food):
                seed += f":{reader.line}" + ("" if reader.food else ":self-activation")
        else:
            seed += ":edges:" + repr(tuple((r.face_id, r.line, r.food, r.depth) for r in self.readers))
        return LINKED_ABILITY_BINDING_PREFIX + sha256(seed.encode("utf-8")).hexdigest()[:24]


def _exclusive_reader_residuals(face, readers):
    """Never retire a blocker that belongs to another printed ability."""
    reader_ids = {node.node_id for edge, node in readers if edge.face_id == face.face_id}
    consumed = set()
    for node in face.nodes:
        if node.node_id in reader_ids:
            for key in node.residual_ids:
                if key in consumed:
                    return None
                consumed.add(key)
    if any(consumed.intersection(node.residual_ids) for node in face.nodes if node.node_id not in reader_ids):
        return None
    return consumed


def _compile_links(faces, *, material_line_for, capability_registry, capability_profile):
    if len({face.face_id for face in faces}) != len(faces):
        return faces
    # Only transform layouts reach this owner as a two-face group.
    names = tuple(SourceReferenceSpec(_normalized(face.face_name)) for face in faces)
    writers, readers = [], []
    for face, sources in zip(faces, names):
        triggers = _food_nodes(face, material_line_for)
        for node in face.nodes:
            if node in triggers:
                writers.append((face, node, True))
            elif (node.kind == "activated_ability" and node.exact
                  and self_linked_activation_scope(node, marked=False)):
                writers.append((face, node, False))
            elif (grant := _printed_grant(node, material_line_for, sources, linked_sources=names)) is not None:
                readers.append((_PrintedReader(face.face_id, node.span.line, *grant), node))

    if len(writers) != 1 or not readers:
        return faces
    face, producer, triggered = writers[0]
    # A grant cannot restore an unavailable writer. Replacing the effect
    # and recomputing dependencies would otherwise make the reader exact.
    if not producer.lowerable or any(row.material and row.residual_id in producer.residual_ids
                                     for row in face.residuals):
        return faces
    edges = tuple(edge for edge, _ in readers)
    # Two nodes claiming the same printed slot cannot establish separate
    # origins even if one is wrapped or one grants to Foods instead.
    slots = {(face.face_id, producer.span.line), *((edge.face_id, edge.line) for edge in edges)}
    if len(slots) != len(edges) + 1:
        return faces
    # A triggered writer can feed a self reader even without a Food reader.
    # Keep Food recipients restricted to the supported triggered producer.
    if not triggered and any(edge.food for edge in edges):
        return faces
    ids = [node.node_id for origin in faces for node in origin.nodes]
    if len(set(ids)) != len(ids):
        return faces
    binding = _PrintedExileLinks(face.face_name, face.face_id, producer.span.line, edges).binding
    authority = (LINKED_SELF_ACTIVATION_CAPABILITY, "zone.exile.linked_ability_pair")
    if triggered:
        writer = replace(producer, effects=graveyard_exile_and_food_effects(binding))
        dependencies = (*producer.capability_dependencies, *LINKED_ACTIVATION_TRIGGER_DEPENDENCIES)
    else:
        exile, counter = producer.effects
        writer = replace(producer, effects=({**exile, LINKED_SELF_ACTIVATION_FIELD: binding}, counter))
        dependencies = (*producer.capability_dependencies, *authority)
    components = [(writer, dependencies)]
    for edge, grant in readers:
        food = edge.food
        descriptor = grant_descriptor(binding) if food else self_grant_descriptor(binding)
        template = "linked-exile-food-activated-grant-v1" if food else "linked-self-exile-activated-grant-v1"
        reader = replace(grant, event=LINKED_EXILE_ACTIVATION_EVENT, lowerable=True, exact=True,
                         template_id=template, handlers=(descriptor,), residual_ids=())
        required = LinkedExileActivatedGrantHandler().capability_dependencies if food else authority
        components.append((reader, tuple(dict.fromkeys((*grant.capability_dependencies, *required)))))

    by_id = {}
    for node, required in components:
        gate = explicit_capabilities_gate(required, capability_registry=capability_registry,
                                          capability_profile=capability_profile)
        if gate.blockers or gate.closure is None:
            return faces
        by_id[node.node_id] = replace(node, capability_dependencies=gate.capabilities,
                                      capability_closure=gate.closure.reachable, capability_profile=gate.closure.profile,
                                      capability_fingerprint=gate.closure.fingerprint)
    updated = []
    for origin in faces:
        consumed = _exclusive_reader_residuals(origin, readers)
        if consumed is None:
            return faces
        # Residual IDs restart on each face. Never consume an absent ID,
        # duplicate row, or a blocker from another line of this face.
        owners = {key: node.span for edge, node in readers if edge.face_id == origin.face_id
                  for key in node.residual_ids}
        rows = [row for row in origin.residuals if row.residual_id in consumed]
        if (len(rows) != len(consumed) or {row.residual_id for row in rows} != consumed
                or any(row.span.line != owners[row.residual_id].line
                       or not (owners[row.residual_id].start <= row.span.start
                               < row.span.end <= owners[row.residual_id].end)
                       for row in rows)):
            return faces
        updated.append(replace(origin, nodes=tuple(by_id.get(node.node_id, node) for node in origin.nodes),
                               residuals=tuple(row for row in origin.residuals if row.residual_id not in consumed)))
    return tuple(updated)


def compile_linked_exile_activation_faces(faces, *, material_line_for, capability_registry, capability_profile,
                                          layout=None):
    faces = tuple(faces)
    groups = (faces,) if layout == "transform" and len(faces) == 2 else tuple((face,) for face in faces)
    updated = []
    for group in groups:
        texts = tuple(_normalized(face.oracle_text) for face in group)
        if any(_STATIC in text or _SELF_STATIC in text for text in texts):
            group = _compile_links(group, material_line_for=material_line_for,
                                   capability_registry=capability_registry, capability_profile=capability_profile)
        for face in group:
            from ..hideaway_model import LINKED_SPELL_CAPABILITY, LINKED_SPELL_PAIR, LINKED_SPELL_TEMPLATE
            from ..rules.hideaway_play import linked_spell_producer
    
            if any(n.template_id == LINKED_SPELL_TEMPLATE and n.exact for n in face.nodes):
                candidates = [n for n in face.nodes if n.exact and n.kind == "activated_ability"
                              and linked_spell_producer(n, marked=False)]
                if len(candidates) == 1:
                    producer, = candidates
                    gate = explicit_capabilities_gate(
                        (*producer.capability_dependencies, LINKED_SPELL_CAPABILITY, "zone.exile.linked_ability_pair"),
                        capability_registry=capability_registry, capability_profile=capability_profile,
                    )
                    if gate.closure and not gate.blockers:
                        marked = replace(producer, effects=({**producer.effects[0], "spell_pair": LINKED_SPELL_PAIR},),
                                         capability_dependencies=gate.capabilities, capability_closure=gate.closure.reachable,
                                         capability_profile=gate.closure.profile, capability_fingerprint=gate.closure.fingerprint)
                        face = replace(face, nodes=tuple(marked if n is producer else n for n in face.nodes))
            updated.append(face)
    return tuple(updated)
