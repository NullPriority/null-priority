"""Resolve setting life through the existing replacement-capable life batch."""
from collections.abc import Mapping
from ..errors import GameRuleError
from ..life_total_setting_model import (
    CONTROLLED_TOUGHNESS_LIFE_KIND, COUNTED_LIFE_TOTAL_KINDS,
    LifeTotalValueSpec, plan_life_total_setting,
)
from ..life_state import LifeChange
from dataclasses import dataclass
from contextvars import ContextVar
from contextlib import contextmanager

# A retry may run the remainder of the stack in the same call. Consume
# this scope exactly once, before any replacement or trigger can reenter.
_RETRY = ContextVar("life_recipient_retry", default=None)


@contextmanager
def retry_recipients(host, answers):
    token = _RETRY.set((host, answers) if answers else None)
    try:
        yield
    finally:
        _RETRY.reset(token)


def _signature(prompt):
    return dict(actor=prompt.actor, source=prompt.source, value=prompt.value.to_dict(),
                members=list(prompt.members), before=prompt.before)



@dataclass(frozen=True, slots=True)
class LifeRecipientPrompt:
    revision: int
    sequence: int
    actor: str
    source: str | None
    value: LifeTotalValueSpec
    members: tuple[str, ...]
    before: int

    def __post_init__(self):
        if (any(type(n) is not int for n in (self.revision, self.sequence, self.before))
                or self.revision < 0 or self.sequence < 0
                or type(self.actor) is not str or not self.actor
                or self.source is not None and type(self.source) is not str
                or type(self.value) is not LifeTotalValueSpec
                or type(self.members) is not tuple or len(self.members) < 2
                or any(type(seat) is not str or not seat for seat in self.members)
                or len(set(self.members)) != len(self.members)):
            raise GameRuleError("Invalid life recipient prompt")


@dataclass(frozen=True, slots=True)
class LifeRecipientSelection:
    prompt: LifeRecipientPrompt
    chooser: str
    recipient: str


class LifeRecipientRequired(GameRuleError):
    """Private prompt for one pool. Never include prior answers in the error."""

    def __init__(self, prompt: LifeRecipientPrompt):
        super().__init__("A team must choose its affected member")
        self.prompt = prompt


def _recipients(host, ledger, players, lives, actor, source, value):
    # Group in first-appearance order, then retain the actual seats' APNAP
    # order for the replacement batch. No effect field supplies an answer.
    groups = {}
    for seat in players:
        groups.setdefault(ledger.owner(seat), []).append(seat)
    retry = _RETRY.get()
    if retry is not None:
        _RETRY.set(None)
        if retry[0] is not host or type(retry[1]) is not list:
            raise GameRuleError("Unexpected life selection context")
    # Read only the current instruction's private, authenticated replay prefix.
    # Validation never consumes entries, even when a replacement later pauses.
    prefix = getattr(host, "private_life_recipients", ())
    if type(prefix) is not tuple:
        raise GameRuleError("Invalid private life selection history")
    if retry is not None:
        if prefix:
            raise GameRuleError("Conflicting life selection histories")
        prefix = tuple(retry[1])
    index = 0
    chosen = set()
    for group in groups.values():
        if len(group) == 1:
            chosen.add(group[0])
            continue
        prompt = LifeRecipientPrompt(
            host.state.revision, host.state.event_sequence, actor, source,
            value, tuple(group), lives[group[0]],
        )
        if index == len(prefix):
            required = LifeRecipientRequired(prompt)
            required.answers = list(prefix) if retry is not None else []
            raise required
        row = prefix[index]
        if retry is not None:
            if (type(row) is not dict or set(row) != {"prompt", "chooser", "recipient"}
                    or row["prompt"] != _signature(prompt)
                    or type(row["prompt"]["before"]) is not int
                    or LifeTotalValueSpec.from_dict(row["prompt"]["value"]) != value
                    or row["chooser"] != group[0]):
                raise GameRuleError("Stale life recipient selection")
            row = LifeRecipientSelection(prompt, row["chooser"], row["recipient"])
        if (type(row) is not LifeRecipientSelection
                or type(row.prompt) is not LifeRecipientPrompt or row.prompt != prompt
                or type(row.chooser) is not str or row.chooser not in group
                or type(row.recipient) is not str or row.recipient not in group):
            raise GameRuleError("Invalid life recipient for the affected team")
        chosen.add(row.recipient)
        index += 1
    if index != len(prefix):
        raise GameRuleError("Unexpected private life selections")
    return tuple(seat for seat in players if seat in chosen)


def _counts(host,kind,players):
    result={}
    for player in players:
        zones=host.state.players[player].zones
        if kind=='library':
            result[player]=len(zones['library']);continue
        cards=tuple(host.state.cards[oid] for oid in zones['battlefield'])
        if any(card.zone!='battlefield' or card.controller!=player for card in cards):
            raise GameRuleError('Life-total count snapshot has contradictory battlefield membership')
        if any(type(card.phased_out) is not bool for card in cards):
            raise GameRuleError('Life-total count snapshot requires known phasing status')
        cards=tuple(card for card in cards if not card.phased_out)
        if kind == "permanents":
            result[player] = len(cards)
            continue
        creatures = [card for card in cards if "creature" in host._type_parts(
            str(host._effective_card_data(card).get("type_line") or "")
        )[0]]
        result[player] = (
            sum(host._numeric_stat(card.object_id, "toughness") for card in creatures)
            if kind == CONTROLLED_TOUGHNESS_LIFE_KIND else len(creatures)
        )
    return result


def apply_set_life_total(host,effect,*,actor,operation,reason):
    from .life_effects import (
        LifeTotalSnapshot, _result, prepare_life_effect_changes, commit_prepared_life_effect_changes,
    )
    allowed={'op','schema_version','value','player','scope','source','cause','reason','_replacement_selections','_runtime_source'}
    if (set(effect)-allowed or effect.get('op')!='set_life_total'
            or type(effect.get('schema_version')) is not int or effect['schema_version']!=1
            or ('player' in effect)==('scope' in effect) or actor not in host.active_seats):
        raise GameRuleError('Life-total setting requires its closed current instruction')
    try:value=LifeTotalValueSpec.from_dict(effect['value'])
    except (ValueError,TypeError,KeyError) as exc:raise GameRuleError(str(exc)) from exc
    if '_runtime_source' in effect:
        from ..semantic_runtime.context import SemanticSourceContext,SemanticNodeError
        raw=effect['_runtime_source']
        if not isinstance(raw,Mapping) or set(raw)!={'stack_ref','object_id','logical_object_id','card_ref'}:
            raise GameRuleError('Life-total setting has malformed authoritative source context')
        try:source=SemanticSourceContext(**raw)
        except (SemanticNodeError,TypeError) as exc:raise GameRuleError(str(exc)) from exc
        if effect.get('source') is not None and effect['source']!=source.card_ref:
            raise GameRuleError('Life-total setting source contradicts its authoritative context')
        effect={**effect,'source':source.card_ref}
    if 'scope' in effect:
        if effect['scope']!='all_active_players':raise GameRuleError('Life-total player scope is unsupported')
        players=tuple(host.apnap_order())
    else:
        if type(effect['player']) is not str or effect['player'] not in host.active_seats:
            raise GameRuleError('Life-total setting requires a surviving affected player')
        players=(effect['player'],)
    if value.kind == CONTROLLED_TOUGHNESS_LIFE_KIND and effect.get("player") != actor:
        raise GameRuleError("Total toughness can set the resolving controller's life only")
    if len(players) != len(set(players)) or (
        'scope' in effect and set(players) != set(host.active_seats)
    ):
        raise GameRuleError("Invalid life setting participants")
    try:
        snapshot = LifeTotalSnapshot.read(host)
        lives = dict(snapshot.totals)
        retry = _RETRY.get()
        players = _recipients(host, snapshot.ledger, players, lives, actor, effect.get("source"), value)
        counts = _counts(host, value.kind, players) if value.kind in COUNTED_LIFE_TOTAL_KINDS else None
        transitions = plan_life_total_setting(
            value, players, lives, starting_life=host.state.config.starting_life, counts=counts,
        )
    except (ValueError, TypeError) as exc:
        raise GameRuleError(str(exc)) from exc
    from ..replacement_effects import ReplacementChoiceRequired
    try:
        prepared = prepare_life_effect_changes(
            host, tuple(LifeChange(item.player, item.delta) for item in transitions),
            effect=effect, actor=actor, reason=reason,
        )
    except ReplacementChoiceRequired as required:
        if retry is not None:
            required.life_answers = retry[1]
        raise
    if snapshot != LifeTotalSnapshot.read(host):
        raise GameRuleError("Life setting snapshot changed before commit")
    commit_prepared_life_effect_changes(host, prepared)
    result=_result(prepared)
    host._log(actor,'effect.life','Life-total setting resolved.',
        {'players':list(players),'requested_totals':{item.player:item.requested_total for item in transitions},
         'deltas':{seat:result.for_player(seat).delta for seat in players},'value':value.to_dict(),**result.to_dict()},
        importance=2,changed_players=list(result.changed_players))
    return {seat:host.state.players[seat].life for seat in players}
