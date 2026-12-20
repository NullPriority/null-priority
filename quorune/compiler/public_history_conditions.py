"""Closed printed current-turn history thresholds over existing typed facts."""

from . import regex_working_set as re

from ..external_entry_state_model import PERMANENT_CARD_TYPES
from ..creature_subtypes import canonical_creature_subtype
from ..public_history_query_model import (
    PublicHistoryQuerySpec, current_creature_counter_placement_query, current_plus_one_counter_placement_query,
    current_source_counter_receipt_query,
)
from ..type_subtype_vocabulary import ARTIFACT_SUBTYPES
from ..continuous_conditions import (
    FixedPublicStateConditionKind, FixedPublicStateConditionSpec, FixedPublicStateFact,
)
from .fixed_numbers import fixed_number

_N=r'a|an|one|two|three|four|five|six|seven|eight|nine|ten|[0-9]+'


def _condition(event,relation='controller',amount=1,*,types_all=(),types_any=(),excluded_types=(),at_most=False,
               reduction='count',origin=None,creature_subtype=None,artifact_subtype=None,exclude_source=False):
    if artifact_subtype is not None or exclude_source:
        version = 4
    else:
        version=2 if origin is not None or event=='card_arrived_graveyard' and any((types_all,types_any,excluded_types)) else 1
    query=PublicHistoryQuerySpec(event,relation,types_all,types_any,excluded_types,reduction,schema_version=version,origin=origin,
                                 creature_subtype=creature_subtype,artifact_subtype=artifact_subtype,exclude_source=exclude_source)
    return FixedPublicStateConditionSpec(FixedPublicStateConditionKind.HISTORY_COUNT_AT_MOST if at_most else FixedPublicStateConditionKind.HISTORY_COUNT_AT_LEAST,
        amount=amount,schema_version=8,history_query=query)


def _counter_placement_condition(text, *, source_pattern):
    if re.fullmatch(r"you(?:'ve| have)? put a counter on a creature this turn", text):
        return FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.HISTORY_COUNT_AT_LEAST,
            amount=1,
            schema_version=8,
            history_query=current_creature_counter_placement_query(),
        )
    received = re.fullmatch(r"a counter was put on (?P<recipient>.+) this turn", text)
    if received is not None and source_pattern is not None and re.fullmatch(source_pattern, received['recipient'], re.I):
        return FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.HISTORY_COUNT_AT_LEAST,
            amount=1,
            schema_version=8,
            history_query=current_source_counter_receipt_query(),
        )
    match = re.fullmatch(
        r"you(?:'ve| have) put one or more \+1/\+1 counters on (?P<recipient>.+) this turn",
        text,
    )
    if match is None:
        return None
    recipient = match["recipient"]
    was_creature = recipient == "a creature"
    if not was_creature and (
        source_pattern is None or re.fullmatch(source_pattern, recipient, re.I) is None
    ):
        return None
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.HISTORY_COUNT_AT_LEAST,
        amount=1,
        schema_version=8,
        history_query=current_plus_one_counter_placement_query(
            source_only=not was_creature, was_creature=was_creature,
        ),
    )


def fixed_public_history_condition(text, *, source_pattern=None):
    qualified = qualified_creature_death_exclusion(text)
    if qualified is not None:return qualified
    text=' '.join(text.strip().rstrip('.').casefold().replace('’',"'").split())
    from _quorune_rules_native import native_eowyn_human_entry_condition
    if native_eowyn_human_entry_condition(text):
        from ..rules.human_entry_history import query as human_entry_query
        return FixedPublicStateConditionSpec(FixedPublicStateConditionKind.HISTORY_COUNT_AT_LEAST,
            amount=1,schema_version=8,history_query=human_entry_query())
    placement = _counter_placement_condition(text, source_pattern=source_pattern)
    if placement is not None:
        return placement
    if text == "an artifact or creature was put into a graveyard from the battlefield this turn":
        return _condition("permanent_arrived_graveyard", "any_player", types_any=("artifact", "creature"))
    if text == "an enchantment was put into your graveyard from the battlefield this turn":
        return _condition("permanent_arrived_graveyard", types_all=("enchantment",))
    if text == "a permanent was put into your hand from the battlefield this turn":
        return _condition("permanent_arrived_hand")
    if text == "one or more cards were put into exile this turn":
        return _condition("card_arrived_exile", "any_player")
    subtype_sacrifice = re.fullmatch(r"you sacrificed (?:a|an) (?P<subtype>[a-z]+) this turn", text)
    if subtype_sacrifice is not None and subtype_sacrifice["subtype"] in ARTIFACT_SUBTYPES:
        return _condition("artifact_subtype_sacrificed", artifact_subtype=subtype_sacrifice["subtype"])
    another_death = re.fullmatch(r"another (?P<subtype>.+?) died under your control this turn", text)
    if another_death is not None:
        subtype = canonical_creature_subtype(another_death["subtype"])
        if subtype is not None:
            return _condition("permanent_died", creature_subtype=subtype, exclude_source=True)
    if text == "a nonland permanent left the battlefield this turn or a spell was warped this turn":
        return FixedPublicStateConditionSpec(FixedPublicStateConditionKind.ANY, schema_version=6, terms=(
            _condition("permanent_left", "any_player", excluded_types=("land",)),
            _condition("spell_warped", "any_player"),
        ))
    if re.fullmatch(r"(?:a card|one or more cards) left your graveyard this turn", text):
        return _condition("card_left_graveyard")
    if re.fullmatch(r"you (?:created|have created) (?:a token|one or more tokens) this turn", text):
        return FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST, amount=1, schema_version=4,
            fact=FixedPublicStateFact.CONTROLLER_TOKENS_CREATED_THIS_TURN,
        )
    if text in {"you haven't cast a spell from your hand this turn",'you have not cast a spell from your hand this turn'}:
        return _condition('spell_cast',amount=0,at_most=True,origin='hand')
    if re.fullmatch(r"you (?:didn't|did not|haven't|have not) cast a spell this turn", text):
        return _condition('spell_cast', amount=0, at_most=True)
    if re.fullmatch(r"you (?:didn't|did not) attack(?: with a creature)? this turn", text):
        return _condition('creature_attacked', amount=0, at_most=True)
    if text == "no creatures died this turn":
        return _condition('creature_died', 'any_player', amount=0, at_most=True)
    descent = re.fullmatch(
        r'you descended(?: (two|three|four|five|six|seven|eight|nine|ten|[1-9][0-9]?) or more times)? this turn',
        text,
    )
    if descent:
        return _condition('card_arrived_graveyard', amount=fixed_number(descent[1] or 'one'),
                          types_any=tuple(sorted(PERMANENT_CARD_TYPES)))
    death=re.fullmatch(rf'(?P<n>{_N})(?P<more> or more)? creatures? died(?P<actor> under your control| under an opponent\'s control)? this turn',text)
    if death:
        amount=fixed_number(death['n'])
        if amount>1 and not death['more']:return None
        return _condition('creature_died','controller' if death['actor']==' under your control' else 'opponents' if death['actor'] else 'any_player',amount)
    entry=re.fullmatch(rf'(?P<n>{_N})(?P<more> or more)? (?P<types>artifacts?|battles?|creatures?|enchantments?|lands?|planeswalkers?|nonland permanents?|permanents?) entered(?: the battlefield)? under (?P<actor>your|an opponent\'s) control this turn',text)
    if entry:
        amount=fixed_number(entry['n'])
        if amount>1 and not entry['more']:return None
        kind=entry['types'].removesuffix('s')
        relation='opponents' if entry['actor']!="your" else 'controller'
        return _condition('permanent_entered',relation=relation,amount=amount,types_all=() if 'permanent' in kind else (kind,),excluded_types=('land',) if kind=='nonland permanent' else ())
    sacrifice=re.fullmatch(rf'you sacrificed (?P<n>{_N})(?P<more> or more)? (?P<types>permanents?|creatures?|artifacts?|lands?) this turn',text)
    if sacrifice:
        amount=fixed_number(sacrifice['n'])
        if amount>1 and not sacrifice['more']:return None
        kind=sacrifice['types'].removesuffix('s')
        return _condition('permanent_sacrificed',amount=amount,types_all=() if kind=='permanent' else (kind,))
    life=re.fullmatch(rf"(?P<actor>you(?: have|'ve)?|a player|an opponent) (?P<verb>gained|lost)(?: (?P<n>{_N}) or more)? life this turn",text)
    if life:
        actor = 'you' if life['actor'].startswith('you') else life['actor']
        relation={'you':'controller','a player':'any_player','an opponent':'opponents'}[actor]
        amount=fixed_number(life['n']) if life['n'] else 1
        return _condition('player_gained_life' if life['verb']=='gained' else 'player_lost_life',relation,amount,
            reduction='sum_amount' if relation=='controller' else 'max_player_amount')
    if text in {'you gained or lost life this turn', 'you gained and lost life this turn'}:
        mode = FixedPublicStateConditionKind.ANY if ' or ' in text else FixedPublicStateConditionKind.ALL
        return FixedPublicStateConditionSpec(mode, schema_version=6,
            terms=(_condition('player_gained_life',reduction='sum_amount'),_condition('player_lost_life',reduction='sum_amount')))
    if re.fullmatch(r"you(?: have|'ve)? cast both a creature spell and a noncreature spell this turn", text):
        return FixedPublicStateConditionSpec(FixedPublicStateConditionKind.ALL, schema_version=6, terms=(
            _condition('spell_cast', types_all=('creature',)),
            _condition('spell_cast', excluded_types=('creature',)),
        ))
    cast=re.fullmatch(rf'you(?: have|\'ve)? cast (?P<n>{_N})(?P<more> or more)? (?P<kind>noncreature |creature |artifact |instant or sorcery )?spells? this turn',text)
    if cast:
        amount=fixed_number(cast['n']);kind=(cast['kind'] or '').strip()
        if amount>1 and not cast['more']:return None
        return _condition('spell_cast',amount=amount,types_all=(kind,) if kind in {'artifact','creature'} else (),
            types_any=('instant','sorcery') if kind=='instant or sorcery' else (),excluded_types=('creature',) if kind=='noncreature' else ())
    if text=='you attacked this turn':return _condition('creature_attacked')
    if text == "you haven't attacked this turn":
        return _condition("creature_attacked", amount=0, at_most=True)
    if text in {'a permanent left the battlefield under your control this turn','a permanent you controlled left the battlefield this turn'}:
        return _condition('permanent_left')
    discard = re.fullmatch(r"(you|a player|an opponent) discarded a card this turn", text)
    if discard:
        return _condition('card_discarded', {'you': 'controller', 'a player': 'any_player', 'an opponent': 'opponents'}[discard[1]])
    if text=='a card was put into your graveyard from anywhere this turn':return _condition('card_arrived_graveyard')
    non_bf = re.fullmatch(
        rf"(?P<n>{_N})(?P<more> or more)? cards? (?:was|were) put into your graveyard "
        r"from anywhere other than the battlefield this turn",
        text,
    )
    if non_bf:
        from ..public_history_query_model import NONBATTLEFIELD_GRAVEYARD_ARRIVAL_QUERY_VERSION

        amount = fixed_number(non_bf["n"])
        if amount > 1 and not non_bf["more"]:
            return None
        query = PublicHistoryQuerySpec(
            "card_arrived_graveyard",
            "controller",
            schema_version=NONBATTLEFIELD_GRAVEYARD_ARRIVAL_QUERY_VERSION,
            excluded_origin="battlefield",
        )
        return FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.HISTORY_COUNT_AT_LEAST,
            amount=amount,
            schema_version=8,
            history_query=query,
        )
    arrival = re.fullmatch(
        r"(?:a|an) (artifact|battle|creature|enchantment|kindred|land|planeswalker|instant|sorcery|permanent) card "
        r"was put into your graveyard from anywhere this turn", text,
    )
    if arrival:
        if arrival[1] == 'permanent':
            return _condition('card_arrived_graveyard', types_any=tuple(sorted(PERMANENT_CARD_TYPES)))
        return _condition('card_arrived_graveyard', types_all=(arrival[1],))
    return None


def qualified_creature_death_exclusion(text):
    material=' '.join(text.strip().rstrip('.').split())
    named=re.fullmatch(r'a creature not named (?P<name>.+?) died this turn',material,re.I)
    typed=re.fullmatch(r'a non-(?P<subtype>[A-Za-z][A-Za-z -]*) creature died this turn',material,re.I)
    if named is None and typed is None:return None
    if named is not None and re.search(r'\bdied\b|\bthis turn\b',named['name'],re.I):return None
    subtype=canonical_creature_subtype(typed['subtype']) if typed is not None else None
    if typed is not None and subtype is None:return None
    query=PublicHistoryQuerySpec('permanent_died','any_player',types_all=('creature',),schema_version=5,
        excluded_name=named['name'] if named is not None else None,excluded_subtype=subtype)
    return FixedPublicStateConditionSpec(FixedPublicStateConditionKind.HISTORY_COUNT_AT_LEAST,
        amount=1,schema_version=8,history_query=query)
