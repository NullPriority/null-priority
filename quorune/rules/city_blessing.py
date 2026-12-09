from __future__ import annotations

"""Canonical acquisition of the persistent CR 702.131 player designation."""

from ..ability_fragments import StaticComponentSpec
from ..characteristic_read_frames import invalidate_characteristic_reads
from ..city_blessing_model import ASCEND_STATIC_HANDLER,CITYS_BLESSING_KEY,player_has_citys_blessing
from ..entry_copy import copiable_oracle_id


def controlled_permanent_count(state, player) -> int:
    battlefield = state.players[player].zones["battlefield"]
    return sum(
        card.zone == "battlefield" and card.controller == player and not card.phased_out
        for object_id in battlefield for card in (state.cards[object_id],)
    )


def award_citys_blessing(host,player,*,reason) -> bool:
    if player not in host.active_seats or player_has_citys_blessing(host.state.players[player]):return False
    if controlled_permanent_count(host.state,player)<10:return False
    invalidate_characteristic_reads(host)
    host.state.players[player].stats[CITYS_BLESSING_KEY]=True
    host._log(player,'player.citys_blessing','Player gained the city\'s blessing.',
        {'player':player,'reason':reason},importance=2,changed_players=[player])
    return True


def synchronize_citys_blessing(host,*,reason='public state changed') -> bool:
    """Acquire from current trusted static components before trigger facts/SBAs."""
    from .enduring_story import synchronize_enduring_story
    story_changed=synchronize_enduring_story(host,reason=reason)
    semantics=getattr(host,'semantics',None)
    if semantics is None or not callable(getattr(host,'_effective_ability_fragments',None)):return story_changed
    handlers = getattr(semantics, 'programs_for_handler', None)
    candidates_by_handler = handlers(ASCEND_STATIC_HANDLER) if callable(handlers) else (
        program for program in semantics.programs()
        if any(handler.get('handler_id') == ASCEND_STATIC_HANDLER for handler in program.handlers)
    )
    programs = {program.key: program for program in candidates_by_handler if program.active_zone == 'battlefield'}
    if not programs:return story_changed
    candidates={seat for seat in host.active_seats if not player_has_citys_blessing(host.state.players[seat])
        and controlled_permanent_count(host.state,seat)>=10}
    if not candidates:return story_changed
    oracle_ids={p.oracle_id for p in programs.values()}
    holders=set()
    for card in (
        host.state.cards[object_id]
        for seat in host.state.turn_order if seat in candidates
        for object_id in host.state.players[seat].zones["battlefield"]
    ):
        if card.controller not in candidates or card.phased_out or copiable_oracle_id(card) not in oracle_ids:continue
        for fragment in host._effective_ability_fragments(card):
            if not isinstance(fragment,StaticComponentSpec):continue
            program=programs.get(fragment.semantic_key)
            if program is not None and host.semantic_program_is_current_trusted(program):
                holders.add(card.controller);break
    changed=False
    for seat in host.state.turn_order:
        if seat in holders:changed=award_citys_blessing(host,seat,reason=reason) or changed
    return changed or story_changed
