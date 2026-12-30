"""Scoped authoring context for the shared native pack producer and child transforms."""

from dataclasses import dataclass, field, replace
import hashlib
import json


COLORS = dict(zip("WUBRGC", ("white", "blue", "black", "red", "green", "colorless"), strict=True))
CARD_TYPES = frozenset(("land", "creature", "artifact", "enchantment", "instant", "sorcery"))
KEYWORDS = {
    "flying": "flying", "reach": "reach", "vigilance": "vigilance", "haste": "haste", "defender": "defender",
    "first strike": "first_strike", "double strike": "double_strike", "trample": "trample",
    "deathtouch": "deathtouch", "lifelink": "lifelink", "menace": "menace", "hexproof": "hexproof", "shroud": "shroud",
    "indestructible": "indestructible",
}


class PackError(ValueError):
    """A required part of the native card/deck pack is unavailable."""


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


@dataclass(slots=True)
class LoweringContext:
    record: object
    program: object
    capabilities: object
    schema_version: int
    current_ability: object = None
    current_instruction_index: int | None = None
    instruction_children: tuple[tuple[str, int], ...] = ()
    current_mode: int | None = None
    source_link: dict | None = None
    token_definitions: dict = field(default_factory=dict)
    aura_enchant: dict | None = None

    def for_ability(self, ability):
        # A failed ability may have discovered a valid derivative before reaching
        # an unsupported sibling. Its provisional children must not escape.
        return replace(self, current_ability=ability, current_instruction_index=None, instruction_children=(),
                       current_mode=None, source_link=None, token_definitions={}, aura_enchant=None)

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
