"""Scoped authoring context for the shared native pack producer and child transforms."""

from dataclasses import dataclass, field, replace


COLORS = dict(zip("WUBRGC", ("white", "blue", "black", "red", "green", "colorless"), strict=True))
CARD_TYPES = frozenset(("land", "creature", "artifact", "enchantment", "instant", "sorcery"))
KEYWORDS = {
    "flying": "flying", "reach": "reach", "vigilance": "vigilance", "haste": "haste", "defender": "defender",
    "first strike": "first_strike", "double strike": "double_strike", "trample": "trample",
    "deathtouch": "deathtouch", "lifelink": "lifelink", "menace": "menace", "hexproof": "hexproof",
    "indestructible": "indestructible",
}


class PackError(ValueError):
    """A required part of the native card/deck pack is unavailable."""


@dataclass(slots=True)
class LoweringContext:
    record: object
    program: object
    capabilities: object
    schema_version: int
    current_ability: object = None
    current_instruction_index: int | None = None
    token_definitions: dict = field(default_factory=dict)
    aura_enchant: dict | None = None

    def for_ability(self, ability):
        # A failed ability may have discovered a valid derivative before reaching
        # an unsupported sibling. Its provisional children must not escape.
        return replace(self, current_ability=ability, current_instruction_index=None, token_definitions={}, aura_enchant=None)

    def for_instruction(self, index):
        return replace(self, current_instruction_index=index)

    def add_token(self, definition):
        if self.current_ability is None or self.current_instruction_index is None or self.schema_version < 2:
            raise PackError("derived token needs an admitted versioned instruction scope")
        parent = self.current_ability.key
        token_id = f"token:{parent}:{self.current_instruction_index}"
        if (definition.get("id") != token_id or definition.get("parent_card") != self.record.oracle_id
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
