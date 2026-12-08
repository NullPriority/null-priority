"""Strict registration for the variable token-tap mana activation."""
from dataclasses import dataclass
from ..rules.token_tap_mana import HANDLER,CAPABILITY,TokenTapManaSpec
from .component_registry import exact_fields
from .context import SemanticNodeError

@dataclass(frozen=True,slots=True)
class TokenTapManaHandler:
    handler_id: str=HANDLER
    schema_version: int=1
    family: str=CAPABILITY
    event: str='activate'
    rule_references: tuple[str,...]=('106.3','118.3','602.2','605.1a','605.3b')
    capability_dependencies: tuple[str,...]=(CAPABILITY,)
    def validate(self,descriptor):
        exact_fields(descriptor,{'handler_id','schema_version','event','ability'},field='token tap mana')
        if descriptor['handler_id']!=HANDLER or type(descriptor['schema_version']) is not int or descriptor['schema_version']!=1 or descriptor['event']!='activate':raise SemanticNodeError('Token tap mana handler identity changed')
        try:return TokenTapManaSpec.from_dict(descriptor['ability'])
        except (TypeError,ValueError,KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
    def lower(self,descriptor,context):
        del context
        return (self.validate(descriptor),)
