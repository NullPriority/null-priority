from __future__ import annotations

"""Lower one creator-scoped token instruction through the typed interpreter."""

from dataclasses import dataclass
from typing import Any, Mapping

from ..fixed_token_production import (
    FIXED_DISTRIBUTED_TOKEN_CAPABILITY_ID,
    FIXED_DISTRIBUTED_TOKEN_OPERATION,
    FixedTokenCreatorScope,
    fixed_token_creator_scope,
    fixed_token_effect_shape_is_closed,
)
from ..replacement.immutable import FrozenMap
from ..rules.committed_quantity_followups import COMMITTED_TOKEN_CREATOR_COUNTS_FIELD
from ..rules.qualified_token_creators import uses_qualified_token_creators, resolved_qualified_token_creators
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from .token_creation_intent import DistributedTokenCreationIntent


def _distributed_creators(raw, actor, apnap):
    from ..rules.tempt_draw_token import CREATORS, resolved_tempt_creators

    if CREATORS in raw:
        return resolved_tempt_creators(raw, actor, apnap), ()
    from ..rules.linked_exile_owner_tokens import OWNERS_FIELD, resolved_linked_exile_token_owners

    if OWNERS_FIELD in raw:
        return resolved_linked_exile_token_owners(raw, apnap), ()
    from ..rules.event_optional_draw_shapes import ACCEPTED_TOKEN_CREATORS_FIELD

    if ACCEPTED_TOKEN_CREATORS_FIELD in raw:
        creators = raw[ACCEPTED_TOKEN_CREATORS_FIELD]
        if (set(raw) != {"op", "controller", "token", ACCEPTED_TOKEN_CREATORS_FIELD}
                or raw["op"] != FIXED_DISTRIBUTED_TOKEN_OPERATION
                or not isinstance(creators, (list, tuple)) or not creators
                or any(type(seat) is not str or seat == actor for seat in creators)
                or tuple(creators) != tuple(seat for seat in apnap if seat in creators)
                or raw["token"]["quantity"] != 1):
            raise ValueError("An opponent offer requires its distinct accepted players in APNAP order")
        return tuple(creators), ()
    if uses_qualified_token_creators(raw):
        return resolved_qualified_token_creators(raw, apnap), ()
    if COMMITTED_TOKEN_CREATOR_COUNTS_FIELD in raw:
        counts = raw[COMMITTED_TOKEN_CREATOR_COUNTS_FIELD]
        fields = {"op", "controller", "token", COMMITTED_TOKEN_CREATOR_COUNTS_FIELD}
        if (set(raw) != fields or raw["op"] != FIXED_DISTRIBUTED_TOKEN_OPERATION
                or raw["token"]["quantity"] != 1 or not isinstance(counts, Mapping)
                or not counts or any(seat not in apnap or type(count) is not int or count <= 0
                                    for seat, count in counts.items())):
            raise ValueError("Committed token counts require current creators and positive quantities")
        creators = tuple(seat for seat in apnap if seat in counts)
        return creators, tuple(counts[seat] for seat in creators)

    scope = fixed_token_creator_scope(raw)
    if scope is FixedTokenCreatorScope.EACH_PLAYER_EXCEPT_TARGET:
        target = raw["target"]
        if type(target) is not str or target not in apnap:
            raise ValueError("Excluded token creator must be a current player")
        return tuple(seat for seat in apnap if seat != target), ()
    if scope is FixedTokenCreatorScope.CONTROLLER_AND_TARGET_OPPONENT:
        target = raw["target"]
        if type(target) is not str or target == actor or target not in apnap:
            raise ValueError("Distributed token target must be a current opponent")
        return tuple(seat for seat in apnap if seat in {actor, target}), ()
    if scope is FixedTokenCreatorScope.CONTROLLER_AND_CHOSEN_OPPONENT:
        opponent = raw["opponent"]
        if type(opponent) is not str or opponent == actor or opponent not in apnap:
            raise ValueError("Distributed token creator must be the chosen current opponent")
        return tuple(seat for seat in apnap if seat in {actor, opponent}), ()
    return tuple(seat for seat in apnap if scope is FixedTokenCreatorScope.EACH_PLAYER or seat != actor), ()


@dataclass(frozen=True, slots=True)
class DistributedTokenCreationHandler:
    handler_id: str = "generic.create-distributed-tokens.v1"
    schema_version: int = 1
    family: str = "effect.token-creation"
    operation: str = FIXED_DISTRIBUTED_TOKEN_OPERATION
    rule_references: tuple[str, ...] = ("101.4", "111.2", "614.16", "616.1")
    capability_dependencies: tuple[str, ...] = (FIXED_DISTRIBUTED_TOKEN_CAPABILITY_ID,)

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        source = context.source
        if source is None:
            raise SemanticNodeError("Distributed tokens require a resolving stack object")
        actor = context.query.require_active_seat(context.actor)
        raw = dict(effect)
        selections = raw.pop("_replacement_selections", ())
        try:
            token = raw["token"]
            if raw["controller"] != actor or token.get("controller") not in {actor, "$controller"}:
                raise ValueError("Distributed token creation controller changed")
            quantity = token.get("quantity")
            zero = type(quantity) is int and quantity == 0
            if not fixed_token_effect_shape_is_closed({
                **token, "controller": "$controller", **({"quantity": 1} if zero else {}),
            }):
                raise ValueError("Distributed token creation requires one closed token definition")
            totals = ()
            if 'committed_exiled_power' in raw:
                creators, quantities = tuple(context.query.apnap_order), ()
                power = raw['committed_exiled_power']
                if set(raw) != {'op','token','controller','committed_exiled_power'} or set(power) != set(creators):
                    raise ValueError('Exile totals require all current players')
                totals = tuple(power[seat] for seat in creators)
            else:
                creators, quantities = _distributed_creators(raw, actor, context.query.apnap_order)
            if not isinstance(selections, (list, tuple)):
                raise ValueError("Distributed token replacement choices must be ordered")
            if zero:
                if raw.get("scope") != FixedTokenCreatorScope.EACH_PLAYER.value:
                    return IntentPlan(
                        operation=self.operation, handler_id=self.handler_id, intents=(), result_shape="by_player",
                    )
                if selections:
                    raise ValueError("Zero token creation has no replacement choices")
                creators = ()
            from ..rules.tempt_draw_token import TREASURE_REWARD_FIELD

            intent = DistributedTokenCreationIntent(
                actor, creators, FrozenMap(token), source.stack_ref,
                source.instruction_pointer, context.default_reason, tuple(selections),
                creator_quantities=quantities, reward_treasure_creators=TREASURE_REWARD_FIELD in raw,
                exiled_power=totals,
            )
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))
