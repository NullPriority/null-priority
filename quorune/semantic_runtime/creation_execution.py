from __future__ import annotations

"""Creation-family intent delegation without growing the generic executor."""

from ..incubate_model import IncubateIntent
from ..replacement.immutable import thaw_value
from .context import SemanticNodeError
from .token_creation_intent import DistributedTokenCreationIntent
from .command_object_execution import COMMAND_OBJECT_INTENT_TYPES,execute_command_object_intent


CREATION_INTENT_TYPES = (*COMMAND_OBJECT_INTENT_TYPES, IncubateIntent, DistributedTokenCreationIntent)


def execute_creation_intent(sink,intent):
    if isinstance(intent,IncubateIntent):
        from ..incubate_execution import execute_incubate_intent
        return intent.controller,execute_incubate_intent(sink,intent)
    from ..rules.exile_distributed_copy import DistributedExileCopiesIntent, commit_distributed_exile_copies
    if isinstance(intent, DistributedExileCopiesIntent):
        return intent.actor, commit_distributed_exile_copies(sink, intent)
    if isinstance(intent, DistributedTokenCreationIntent):
        from ..token_creation import create_distributed_tokens

        item = sink.state.stack[-1] if sink.state.stack else None
        if (item is None or item.ref != intent.stack_ref or item.controller != intent.actor
                or item.context.get("currently_resolving") is not True):
            raise SemanticNodeError("Distributed tokens require their current resolving stack item")
        if intent.reward_treasure_creators:
            from ..rules.tempt_draw_token import FIELD, UPKEEP_TREASURE_OFFER_VERSION, offer_runtime_dependencies

            program = sink.semantics.get(item.semantic_key)
            if (program is None or not sink.semantic_program_is_current_trusted(program)
                    or len(program.effects) != 1 or program.effects[0].get(FIELD) != UPKEEP_TREASURE_OFFER_VERSION
                    or not offer_runtime_dependencies(program)):
                raise SemanticNodeError("The Treasure reward requires its original resolving upkeep trigger")
        created = create_distributed_tokens(
            sink, intent.creators, token=thaw_value(intent.token),
            stack_ref=f"{intent.stack_ref}:{intent.instruction_pointer}",
            reason=intent.reason, creator_quantities=intent.creator_quantities,
            replacement_selections=thaw_value(intent.replacement_selections),
        )
        if intent.reward_treasure_creators:
            from ..fixed_token_production import treasure_token_effect
            from ..rules.committed_quantity_followups import CommittedQuantityFollowup
            from ..replacement.immutable import FrozenMap

            creators = {sink._resolve_object(intent.actor, ref, zones={"battlefield"}).owner for ref in created}
            if not creators.issubset(intent.creators):
                raise SemanticNodeError("The Treasure reward needs its committed opponent creators")
            effect = treasure_token_effect(len(creators)) if creators else None
            return intent.actor, CommittedQuantityFollowup((FrozenMap(effect),) if effect is not None else ())
        return intent.actor, created
    return execute_command_object_intent(sink,intent)
