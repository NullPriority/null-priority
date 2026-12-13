"""Current-board checks for the historical witness of a compiled damage loop."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .characteristic_read_frames import characteristic_read_frame
from .death_history_names import DEATH_RULES_NAMES_FIELD, capture_departure_rules_names
from .loop_shortcut import _actions, _at_boundary, _detached_session
from .loop_turn_fact_program import LoopTurnFactProgram, prior_native_cycle
from .shared_creature_type_model import canonical_creature_types

if TYPE_CHECKING:
    from .loop_shortcut import _Pattern
    from .session import CommanderSession


def checked_prior_witness(session: CommanderSession, pattern: _Pattern) -> LoopTurnFactProgram | None:
    """Reuse observed facts only when current sources, prices and public fields agree."""
    state, engine = session.state, session.engine
    history = state.turn_history
    if (history is None or not _at_boundary(session.card_db, state, pattern)
            or history.death_name_history_version != 1 or history.permanent_entry_token_history_version != 1):
        return None
    moving, feeder = state.cards[pattern.ballista], state.cards[pattern.feeder]
    witness = prior_native_cycle(history.events, proposer=pattern.proposer, moving_object=moving.object_id,
                                 feeder_incarnation=feeder.logical_object_id)
    if witness is None:
        return None

    actions = {offer["id"]: offer for offer in _actions(session, pattern.proposer)}
    ping, sacrifice = actions.get(pattern.ping_action), actions.get(pattern.sacrifice_action)
    if not _fixed_action_pair(engine, pattern, moving, feeder, ping, sacrifice):
        return None
    return witness if current_witness_facts_match(session, pattern, witness) else None


def actions_after_departure_match(session: CommanderSession, pattern: _Pattern) -> bool:
    """Rebuild the next pair against the surviving board without minting a decision."""
    from .rules.activation.proposal import build_activation_offer

    # Pricing and targeting may update decision diagnostics. Rechecking a
    # projected segment must not change the ordinary journal or replay hash.
    engine = _detached_session(session).engine
    state = engine.state
    moving, feeder = state.cards[pattern.ballista], state.cards[pattern.feeder]
    offers = []
    with characteristic_read_frame(engine):
        for source, action in ((moving, pattern.ping_action), (feeder, pattern.sacrifice_action)):
            if source.zone != "battlefield" or source.controller != pattern.proposer or source.phased_out:
                return False
            abilities = engine._activated_abilities(source)
            ability = next((row for row in abilities if f"activate:{source.ref}:{row.ability_id}" == action), None)
            if ability is None:
                return False
            result = build_activation_offer(engine, pattern.proposer, source, ability, _catalog=abilities)
            if result.status != "payable" or result.offer is None:
                return False
            offers.append(result.offer.to_dict())
        return _fixed_action_pair(engine, pattern, moving, feeder, *offers)


def _fixed_action_pair(engine, pattern, moving, feeder, ping, sacrifice) -> bool:
    if ping is None or sacrifice is None:
        return False
    groups = (ping.get("target_schema") or {}).get("groups") or ()
    if not any(group.get("id") == pattern.target_group and pattern.target in group.get("legal_refs", ())
               for group in groups):
        return False
    price = ping.get("cost_summary") or {}
    removal = price.get("remove_source_counter") or {}
    cost = sacrifice.get("cost_summary") or {}
    choices = cost.get("choose_cost") or []
    if (set(price) != {"remove_source_counter"} or removal.get("amount") != 1
            or removal.get("counter_name") != "+1/+1" or set(cost) != {"choose_cost"} or len(choices) != 1
            or choices[0].get("k") != "sacrifice_one" or choices[0].get("n") != 1
            or moving.ref not in (choices[0].get("legal_refs") or [])):
        return False
    with characteristic_read_frame(engine):
        for source, offer, effect in (
            (moving, ping, {"op": "damage", "source": "$source", "target": "$target.0", "amount": 1}),
            (feeder, sacrifice, {"op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1",
                                "amount": 1, "source": "$source"}),
        ):
            ability = next((row for row in engine._activated_abilities(source)
                            if row.ability_id == offer.get("ability")), None)
            program = engine.semantics.get(ability.builtin_semantic_key) if ability is not None else None
            if (ability is None or ability.activation_limit is not None or ability.activation_conditions
                    or ability.sorcery_speed or any(ability.mana.values())
                    or program is None or program.effects != [effect] or not engine.semantic_program_is_current_trusted(program)):
                return False
    return True


def current_witness_facts_match(session: CommanderSession, pattern: _Pattern, witness: LoopTurnFactProgram) -> bool:
    """Recheck public look-back fields after a change in the active table."""
    state, engine = session.state, session.engine
    moving, feeder = state.cards[pattern.ballista], state.cards[pattern.feeder]
    with characteristic_read_frame(engine):
        moving_data = engine._effective_card_data(moving)
        feeder_data = engine._effective_card_data(feeder)
        names = capture_departure_rules_names(engine, moving, moving_data).get(DEATH_RULES_NAMES_FIELD)
    moving_types, moving_subtypes, _ = engine._type_parts(str(moving_data.get("type_line") or ""))
    feeder_types, feeder_subtypes, _ = engine._type_parts(str(feeder_data.get("type_line") or ""))
    plain_types = tuple(sorted(moving_types))
    full_types = tuple(sorted(moving_types | moving_subtypes))
    full_feeder = tuple(sorted(feeder_types | feeder_subtypes))
    expected_types = ((), *([plain_types] * 6), (), (), *([full_types] * 3), plain_types,
                      *([full_feeder] * 3), (), full_types)
    expected_amounts = (1, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 0, 1, 1, 1, 1, 1)
    history = state.turn_history
    expected_subtypes = {2: tuple(sorted(moving_subtypes))}
    if getattr(history, "entry_creature_subtype_history_version", None) == 1:
        expected_subtypes[12] = canonical_creature_types(moving_subtypes)
    for index, row in enumerate(witness.witness):
        if (row.types != expected_types[index] or row.amount != expected_amounts[index]
                or row.actor != (None if index in {8, 16} else pattern.proposer)
                or row.origin != ("battlefield" if index == 1 else None)
                or row.token != (False if index in {2, 12} else None)
                or row.rules_names != (names if index == 2 else None)
                or row.creature_subtypes != expected_subtypes.get(index)
                or row.spell_colors is not None or row.treasure_mana_spent is not None):
            return False
    return True
