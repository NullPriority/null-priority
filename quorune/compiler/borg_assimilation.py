"""Source-spanned Assimilate triggers over linked exile and a supplied library."""
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
native_borg_assimilation_line = native.native_borg_assimilation_line
from ..rules.borg_assimilation import DEPENDENCIES, TEMPLATE, pair, condition, effect, target_schema
from .gated_node import build_gated_triggered_node


_LIBRARY_MATERIAL = (
    "Whenever The Borg Queen enters or attacks, target opponent exiles cards from the top of their "
    "library until they exile a creature card. Assimilate that card. They put the rest on the bottom "
    "in a random order."
)


def linked_graveyard_assimilation_compiler(fallback, rows):
    """Reserve both printed slots before the generic single-line graveyard exile."""
    from ..rules import borg_assimilation as borg
    from ..rules import linked_death_upkeep as linked

    if len(rows) != 2:
        return None
    entry, attack = rows
    if (entry[1].casefold().replace("’", "'") != "when this creature enters, exile target opponent's graveyard."
            or attack[1].casefold() != "whenever this creature attacks, assimilate a creature card exiled with it."):
        return None

    def compile_trigger(**values):
        span = values["span"]
        if span not in (entry[2], attack[2]):
            return fallback(**values)
        first = span == entry[2]
        original = entry if first else attack
        if values["line"] != original[0] or values.get("material_line", original[1]) != original[1]:
            return fallback(**values)
        face = values["node_id"].rsplit(":n", 1)[0]
        binding = borg.graveyard_pair(face, entry[2].line, attack[2].line)
        result = (linked.instruction(binding, "exile", version=linked.GRAVEYARD_ASSIMILATION_VERSION)
                  if first else borg.attack_effect(binding))
        return build_gated_triggered_node(
            node_id=values["node_id"], line=values["line"], span=span,
            dependencies=linked.ASSIMILATION_EXILE_DEPENDENCIES if first else borg.ATTACK_DEPENDENCIES,
            capability_registry=values["capability_registry"], capability_profile=values["capability_profile"],
            residuals=values["residuals"], event="permanent.enter.self" if first else "creature.attacks",
            event_condition=None if first else borg.attack_condition(),
            reason="The graveyard exile and attack must retain the same linked creature-card identities",
            template_id=borg.EXILE_TEMPLATE if first else borg.ATTACK_TEMPLATE, effects=(result,),
            target_schema=linked.OPPONENT_GRAVEYARD_TARGET if first else None,
            mechanics=("cr-603-handling-triggered-abilities", "cr-115-targets" if first else "assimilate"),
        )

    return compile_trigger


def node(*,node_id,line,material_line,span,oracle_id,face_id,capability_registry,capability_profile,residuals):
    if material_line == _LIBRARY_MATERIAL:
        from ..rules import borg_assimilation as borg
        from ..rules.condition_schema_common import opponent_player_target_schema

        return build_gated_triggered_node(
            node_id=node_id, line=line, span=span, dependencies=borg.LIBRARY_DEPENDENCIES,
            capability_registry=capability_registry, capability_profile=capability_profile,
            residuals=residuals, event="permanent.enter", event_condition=condition(),
            reason="Exile through the first creature, assimilate that card and randomly bottom the rest.",
            template_id=borg.LIBRARY_TEMPLATE, target_schema=opponent_player_target_schema(),
            effects=(borg.library_effect(oracle_id, face_id, span.line, span.start, span.end),),
            mechanics=("assimilate", "cr-603-handling-triggered-abilities", "cr-115-targets", "cr-613-layers"),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed_multi_event_subscription"),
        )
    if not native_borg_assimilation_line(' '.join(material_line.split())):return None
    binding=pair(oracle_id,face_id,span.line)
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event='permanent.enter',
        reason='Assimilation needs its exact linked exile and entry form',
        template_id=TEMPLATE, effects=(effect(binding),),
        event_condition=condition(), target_schema=target_schema(),
        mechanics=('cr-603-handling-triggered-abilities', 'cr-115-targets'),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, 'fixed_multi_event_subscription'),
    )
