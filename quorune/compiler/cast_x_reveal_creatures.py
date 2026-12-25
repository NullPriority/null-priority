"""Lower the complete counted public reveal for a source-cast X trigger."""
from ..native_rules import native
native_cast_x_nonland_clause = native.native_cast_x_nonland_clause
from ..rules import cast_x_nonland as single
from ..native_rules import native
native_reveal_until_creatures_clause = native.native_reveal_until_creatures_clause
from ..rules.cast_x_reveal_creatures import TEMPLATE, effect


def counted_reveal_trigger_compiler(record, compile_trigger):
    if record.faces or record.mana_cost.count('{X}') != 1:
        return compile_trigger

    def compile_with_cast_x(**values):
        material = ' '.join(values['material_line'].split())
        prefix = 'When you cast this spell, '
        if material.startswith(prefix) and native_cast_x_nonland_clause(material[len(prefix):]):
            def single_result(body, **_context):
                if native_cast_x_nonland_clause(' '.join(body.split())):
                    return single.MECHANIC + '-v1', (single.effect(),), None, (single.MECHANIC,)
                return None, (), None, ()

            return compile_trigger(**{**values, 'trigger_effect_template': single_result})
        if not material.startswith(prefix) or not native_reveal_until_creatures_clause(material[len(prefix):]):
            return compile_trigger(**values)

        def result(body, **_context):
            if native_reveal_until_creatures_clause(' '.join(body.split())):
                return TEMPLATE, (effect(),), None, ('cast-x-creature-reveal-partition',)
            return None, (), None, ()

        return compile_trigger(**{**values, 'trigger_effect_template': result})
    return compile_with_cast_x
