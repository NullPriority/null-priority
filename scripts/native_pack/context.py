"""Scoped authoring context for the shared native pack producer and child transforms."""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
import hashlib
import json

from quorune.card_programs.adapters import _record_faces
from quorune.card_programs.model import CardProgramError, _ability_face_id


COLORS = dict(zip("WUBRGC", ("white", "blue", "black", "red", "green", "colorless"), strict=True))
CARD_TYPES = frozenset(("land", "creature", "artifact", "enchantment", "instant", "sorcery"))
# Exact mirror of `pub enum Keyword` in rust/rules-runtime/src/game/artifacts.rs.
KEYWORDS = {
    "flying": "flying", "reach": "reach", "vigilance": "vigilance", "haste": "haste", "defender": "defender",
    "first strike": "first_strike", "double strike": "double_strike", "trample": "trample",
    "deathtouch": "deathtouch", "lifelink": "lifelink", "menace": "menace", "hexproof": "hexproof", "shroud": "shroud",
    "indestructible": "indestructible", "phasing": "phasing", "banding": "banding",
}


def is_exact_int(value, expected):
    return type(value) is int and value == expected


def is_version_one(value):
    return is_exact_int(value, 1)


def is_int_in_range(value, minimum, maximum):
    return type(value) is int and minimum <= value <= maximum


def is_u16(value):
    return is_int_in_range(value, 0, 2**16 - 1)


def is_positive_u16(value):
    return is_int_in_range(value, 1, 2**16 - 1)


class PackError(ValueError):
    """A required part of the native card/deck pack is unavailable."""


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


@dataclass(frozen=True, slots=True)
class VerifiedSourceFace:
    face_id: str
    type_line: str
    oracle_text: str
    mana_cost: str | None


def _verified_source_faces(record, program):
    """Join the stock-compiled face order to the original printed face rows."""
    ids = tuple(face.face_id for face in program.faces)
    if (program.oracle_id != record.oracle_id or not ids or len(set(ids)) != len(ids)
            or (not record.faces and ids != ("front",))
            or (record.faces and (
                len(record.faces) != len(ids) or any(not isinstance(row, Mapping) for row in record.faces)
            ))):
        raise PackError("original printed face roster does not match the compiled program")
    # Match the stock compiler's physical source-face IDs in original row order.
    # CardProgram sorts by ID, which is independent of this printed order.
    source_ids = tuple(str(row.get("name") or f"face-{index + 1}")
                       for index, row in enumerate(record.faces)) if record.faces else ("front",)
    if len(set(source_ids)) != len(source_ids):
        raise PackError("original printed face identity is ambiguous")
    try:
        expected = _record_faces(record, compiled_face_ids=source_ids)
    except CardProgramError as error:
        raise PackError("original printed face roster could not be bound") from error

    rows = record.faces or ({"name": record.name, "type_line": record.type_line,
                             "oracle_text": record.oracle_text, "mana_cost": record.mana_cost},)
    original_by_id = {}
    for source, row in zip(expected, rows, strict=True):
        name, type_line = row.get("name"), row.get("type_line")
        oracle_text, mana_cost = row.get("oracle_text"), row.get("mana_cost")
        if oracle_text is None:
            oracle_text = ""
        if (not isinstance(name, str) or not name.strip()
                or not isinstance(type_line, str) or not type_line.strip()
                or not isinstance(oracle_text, str) or (mana_cost is not None and not isinstance(mana_cost, str))):
            continue
        original_by_id[source.face_id] = (source, type_line, oracle_text, mana_cost)
    verified = {}
    for face in program.faces:
        if (local := original_by_id.get(face.face_id)) is not None and face == local[0]:
            verified[face.face_id] = VerifiedSourceFace(face.face_id, *local[1:])
    return verified


@dataclass(slots=True)
class LoweringContext:
    record: object
    program: object
    capabilities: object
    schema_version: int
    current_ability: object = None
    current_face: VerifiedSourceFace | None = None
    current_instruction_index: int | None = None
    instruction_children: tuple[tuple[str, int], ...] = ()
    current_mode: int | None = None
    source_link: dict | None = None
    token_definitions: dict = field(default_factory=dict)
    aura_enchant: dict | None = None
    implicit_spell_cost: dict | None = None
    admitted_addons: dict | None = None
    qualified_keyword_tags: tuple[str, ...] = ()
    _source_faces: dict[str, VerifiedSourceFace] | None = field(default=None, init=False, repr=False)
    _source_face_error: str | None = field(default=None, init=False, repr=False)

    def _ability_source_face_id(self, ability):
        explicit = ability.provenance.get("face_id")
        if self.record.faces:
            return explicit if isinstance(explicit, str) and explicit.strip() else None
        return _ability_face_id(ability)

    def is_current_face(self, ability):
        return self.current_face is not None and self._ability_source_face_id(ability) == self.current_face.face_id

    def for_ability(self, ability):
        # A failed ability may have discovered a valid derivative before reaching
        # an unsupported sibling. Its provisional children must not escape.
        if self._source_faces is None and self._source_face_error is None:
            try:
                self._source_faces = _verified_source_faces(self.record, self.program)
            except PackError as error:
                self._source_face_error = str(error)
        if self._source_face_error is not None:
            raise PackError(self._source_face_error)
        face_id = self._ability_source_face_id(ability)
        face = self._source_faces.get(face_id)
        if face is None:
            raise PackError("ability has no unambiguous verified original printed face")
        return replace(self, current_ability=ability, current_face=face, current_instruction_index=None, instruction_children=(),
                       current_mode=None, source_link=None, token_definitions={}, aura_enchant=None,
                       implicit_spell_cost=None, admitted_addons=None, qualified_keyword_tags=())

    def repeatable_addons(self):
        if self.schema_version < 6:
            return {}
        if self.admitted_addons is None:
            from .costs import verified_repeatable_addons

            self.admitted_addons = verified_repeatable_addons(self)
        return self.admitted_addons

    def addon_slot(self, instance_id):
        binding = self.repeatable_addons().get(instance_id)
        if binding is None:
            raise PackError("repeatable price operand lacks its exact authored source slot")
        return binding["slot"]

    def for_instruction(self, index):
        return replace(self, current_instruction_index=index, instruction_children=())

    def for_mode(self, mode):
        if self.schema_version < 4 or type(mode) is not int or not 0 <= mode < 2**16:
            raise PackError("invalid authored mode ordinal")
        return replace(self, current_mode=mode)

    def for_child(self, branch, slot):
        if (self.schema_version < 4 or self.current_instruction_index is None
                or branch not in ("sequence", "optional", "then", "else")
                or type(slot) is not int or not 0 <= slot < 2**16 or len(self.instruction_children) >= 4):
            raise PackError("child lacks a bounded authored instruction address")
        return replace(self, instruction_children=(*self.instruction_children, (branch, slot)))

    def token_scope(self):
        if self.current_ability is None or self.current_instruction_index is None or self.schema_version < 2:
            raise PackError("derived token needs an admitted versioned instruction scope")
        if self.current_mode is not None:
            raise PackError("modal derivative identity requires an independently supported parent namespace")
        parent = self.current_ability.key
        if not self.instruction_children:
            return f"token:{parent}:{self.current_instruction_index}", None
        path = {
            "root": self.current_instruction_index,
            "children": [{"branch": branch, "slot": slot} for branch, slot in self.instruction_children],
        }
        address = {"kind": "native-nested-token-v4", "ability": parent, "path": path}
        return f"token:v4:{hashlib.sha256(canonical_json(address)).hexdigest()}", path

    def add_token(self, definition):
        token_id, path = self.token_scope()
        parent = self.current_ability.key
        if (definition.get("id") != token_id or definition.get("instruction_path") != path
                or definition.get("parent_card") != self.record.oracle_id
                or definition.get("parent_ability") != parent or token_id in self.token_definitions):
            raise PackError("derived token does not uniquely bind its actual parent instruction")
        self.token_definitions[token_id] = definition

    def accept_children(self, ability_context):
        if set(self.token_definitions).intersection(ability_context.token_definitions):
            raise PackError("duplicate derived token binding across abilities")
        self.token_definitions.update(ability_context.token_definitions)
        if ability_context.aura_enchant is not None:
            if self.aura_enchant is not None:
                raise PackError("multiple Enchant declarations require an explicit supported composition")
            self.aura_enchant = ability_context.aura_enchant
        if ability_context.implicit_spell_cost is not None:
            if self.implicit_spell_cost is not None:
                raise PackError("multiple authored prices for the ordinary permanent placement")
            self.implicit_spell_cost = ability_context.implicit_spell_cost
