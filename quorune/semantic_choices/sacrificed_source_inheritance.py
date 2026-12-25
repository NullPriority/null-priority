"""Choice-registry adapter for native paid-source inheritance."""
from dataclasses import dataclass
from ..native_rules import native
from ..rules.sacrificed_source_inheritance import CAPABILITY, OPERATION

SELECT = 'choose_sacrificed_source_equipment'
PLACE = 'place_sacrificed_source_counters'
FIELDS = {'op', 'schema_version', 'player', 'card', 'source', 'counters', 'equipment', 'stack'}


@dataclass(frozen=True, slots=True)
class SacrificedSourceInheritanceChoice:
    operation: str
    handler_id: str
    schema_version: int = 1
    rule_references: tuple[str, ...] = ('122.1', '301.5', '400.7', '602.2b', '608.2')
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = ('player', 'card', 'source', 'counters', 'equipment', 'stack', '_offered')
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ('prompt', 'legal_actions.choice_schema.legal_refs')
    mutation_path: tuple[str, ...] = ('grant_keyword_until_end_of_turn', 'place_counters', 'attach')
    replay_fixture: str = 'sacrificed-source-counter-equipment-inheritance'
    test_modules: tuple[str, ...] = ('tests.test_zack_fair_c10',)

    def prepare(self, effect, context):
        return native.C10Zack.prepare_choice(self.operation, effect, context)

    def complete(self, continuation, response, query):
        return native.C10Zack.complete_choice(self.operation, continuation, response, query)


HANDLERS = (SacrificedSourceInheritanceChoice(OPERATION, 'choice.sacrificed-source-inheritance.v1'),
            SacrificedSourceInheritanceChoice(PLACE, 'choice.sacrificed-source-counters.v1'),
            SacrificedSourceInheritanceChoice(SELECT, 'choice.sacrificed-source-equipment.v1'))
