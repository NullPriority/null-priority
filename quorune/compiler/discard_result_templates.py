"""Complete whole-hand discard instructions with explicitly linked draw counts."""
from . import regex_working_set as re
from ..discard_result_model import (
    DAMAGE_RECIPIENT_REFERENCE, DISCARD_RESULT_MECHANIC, DISCARD_RESULT_OPERATION, SELECTED_LAND_DISCARD_RESULT_VERSION,
    DISCARD_TYPES_TEMPLATE, discard_types_effects, event_player_discard_result_effect,
)
from ..event_player_modifier_model import DEFENDING_PLAYER_REFERENCE
from ..discard_result_model import FIXED_SUBSET_DISCARD_DRAW_MECHANIC
from ..discard_result_model import VARIABLE_SUBSET_DISCARD_DRAW_MECHANIC
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number


def land_discard_life_node(*, material_line, **source):
    text = " ".join(material_line.split())
    if text.casefold() != "whenever you discard one or more land cards, each opponent loses 2 life.":
        return None
    from ..discard_effect_origin import DISCARD_BATCH_EVENT
    from ..rules.discarded_card_exile import (
        LAND_DISCARD_DEPENDENCIES, LAND_DISCARD_TEMPLATE, land_discard_condition,
    )
    from .gated_node import build_gated_triggered_node
    from .life_templates import fixed_life_effect_template

    result = fixed_life_effect_template(text.partition(", ")[2])
    if result is None or result.target_schema is not None:
        return None
    return build_gated_triggered_node(
        **source, event=DISCARD_BATCH_EVENT, template_id=LAND_DISCARD_TEMPLATE,
        event_condition=land_discard_condition(), dependencies=LAND_DISCARD_DEPENDENCIES,
        mechanics=("cr-603-handling-triggered-abilities", *result.mechanics), effects=result.effects,
        reason="One committed land discard group causes one life loss for each opponent",
    )


def discard_types_template(text):
    """The caller admits only spells with an announced X available."""
    if re.fullmatch(
        r"Draw X cards, then discard X cards[.] Create a 1/1 white Spirit creature token "
        r"with flying for each card type among cards discarded this way[.]",
        " ".join(text.split()), re.I,
    ) is None:
        return None
    return (
        DISCARD_TYPES_TEMPLATE, discard_types_effects(), None,
        ("cr-121-drawing-a-card", DISCARD_RESULT_MECHANIC),
    )


def source_entry_creature_discard_or_exile_template(body):
    if re.fullmatch(r"Exile it unless you discard a creature card[.]", body, re.I) is None:
        return None
    from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC
    from ..rules.source_entry_discard_exile import entry_discard_exile_effect

    return ("source-entry-discard-or-exile-v1", (entry_discard_exile_effect(),), None,
            (FIXED_EFFECT_PAYMENT_MECHANIC,))


def selected_land_discard_result_template(body):
    if re.fullmatch(
        r'You may discard any number of land cards\. Put that many \+1/\+1 counters on this creature and draw that many cards\.',
        ' '.join(body.split()), re.I,
    ):
        effect = {'op': DISCARD_RESULT_OPERATION, 'schema_version': SELECTED_LAND_DISCARD_RESULT_VERSION,
            'actor': '$controller', 'players': ['$controller'], 'reduction': 'own', 'offset': 0}
        return 'source-entry-selected-land-discard-result-v4', (effect,), None, (DISCARD_RESULT_MECHANIC,)
    return None


def event_player_discard_result_template(binding, body):
    """Bind one printed whole-hand result to its own combat or damage occurrence."""
    if binding.active_zone != 'battlefield' or body != binding.body:
        return None
    scope = (binding.event.value, binding.variant)
    if scope == ('creature.becomes_blocked', 'this_creature_becomes_blocked'):
        subject, player = 'defending player', DEFENDING_PLAYER_REFERENCE
    elif scope == ('damage.dealt.self', 'source_damage_player'):
        subject, player = 'that player', DAMAGE_RECIPIENT_REFERENCE
    else:
        return None
    if not re.fullmatch(rf'{subject} discards all the cards in their hand, then draws that many cards\.', body, re.I):
        return None
    return ('event-player-whole-hand-discard-result-v3', (event_player_discard_result_effect(player),),
            None, (DISCARD_RESULT_MECHANIC,))


def selected_opponent_discard_draw_template(text):
    from ..rules.selected_discard_draw import SELECTED_DISCARD_DRAW_MECHANIC, selected_discard_draw_choice

    if re.fullmatch(r"Each (?:other player|opponent) discards a card\. "
                    r"You draw a card for each card discarded this way\.", " ".join(text.split()), re.I) is None:
        return None
    return ("selected-opponent-discard-draw-v1", (selected_discard_draw_choice(),),
            None, (SELECTED_DISCARD_DRAW_MECHANIC,))


_OPPONENT_DISCARD_SHORTFALL = re.compile(
    r"each opponent discards (?:a|one) card\. "
    r"(?:for each opponent who can['’]t, you draw a card|draw a card for each opponent unable to discard this way)\.", re.I,
)


def opponent_discard_shortfall_matches(text):
    return _OPPONENT_DISCARD_SHORTFALL.fullmatch(" ".join(text.split())) is not None


def attack_discard_shortfall_result(binding, body):
    if ((binding.event.value, binding.variant, binding.active_zone) != ("creature.attacks", "source_attacks", "battlefield")
            or body != binding.body or not opponent_discard_shortfall_matches(body)):
        return None
    from ..rules.selected_discard_draw import (
        ATTACK_DISCARD_SHORTFALL_VERSION, SELECTED_DISCARD_DRAW_MECHANIC, selected_discard_draw_choice,
    )

    return ("self-attack-opponent-discard-shortfall-v2",
            (selected_discard_draw_choice(version=ATTACK_DISCARD_SHORTFALL_VERSION),),
            None, (SELECTED_DISCARD_DRAW_MECHANIC,))


def discard_result_draw_template(text):
    body = ' '.join(text.strip().split())
    from ..native_rules import native

    if native.native_optional_controller_whole_hand_redraw_text(body):
        from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate

        result = {"op": DISCARD_RESULT_OPERATION, "schema_version": 1, "actor": "$controller",
                  "players": ["$controller"], "reduction": "own", "offset": 0}
        return FixedOptionalEffectTemplate(
            "optional-controller-whole-hand-result-draw-v1", (result,), None,
            (FIXED_OPTIONAL_EFFECT_MECHANIC, DISCARD_RESULT_MECHANIC),
        ).compiled()
    variable = re.fullmatch(r'(?:You )?discard any number of cards, then draw that many cards(?P<extra> plus one)?\.', body, re.I)
    if variable is not None:
        return 'variable-subset-discard-draw-v3', ({'op':'discard_draw_up_to','schema_version':3,
            'maximum':'hand_size','draw_offset':int(bool(variable['extra']))},), None, (VARIABLE_SUBSET_DISCARD_DRAW_MECHANIC,)
    subset = re.fullmatch(
        rf'(?:You )?discard up to (?P<maximum>{FIXED_COUNT_PATTERN}) cards?, then draw that many cards\.', body, re.I,
    ) or re.fullmatch(
        rf'You may discard up to (?P<maximum>{FIXED_COUNT_PATTERN}) cards?\. If you do, draw that many cards\.',
        body, re.I,
    )
    if subset is not None:
        maximum = fixed_number(subset['maximum'])
        if maximum > 0:
            return 'fixed-subset-discard-draw-v2', ({'op':'discard_draw_up_to','schema_version':2,'maximum':maximum},), None, (FIXED_SUBSET_DISCARD_DRAW_MECHANIC,)
        return None
    match = re.fullmatch(r'(?:(?P<subject>Each player|You) )?discards? '
        r'(?:(?:all the cards in )?(?P<hand>their|your)(?: entire)? hands?)'
        r'(?:, then| and|\. Then) draws? (?P<count>that many cards(?: plus one| minus one)?|'
        r'cards equal to the (?:greatest number of cards a player discarded this way|number of cards you discarded this way))\.', body, re.I)
    if match is None:return None
    subject = (match['subject'] or 'You').casefold()
    if (subject == 'you') != (match['hand'].casefold() == 'your'):return None
    count = match['count'].casefold()
    if 'greatest' in count and subject != 'each player':return None
    if 'you discarded' in count and subject != 'you':return None
    reduced = count.endswith('minus one')
    version = 2 if reduced else 1
    effect = {'op': DISCARD_RESULT_OPERATION, 'schema_version': version, 'actor': '$controller',
        'players': 'all' if subject == 'each player' else ['$controller'],
        'reduction': 'greatest' if 'greatest' in count else 'own', 'offset': -1 if reduced else int(count.endswith('plus one'))}
    return f'whole-hand-discard-result-draw-v{version}', (effect,), None, (DISCARD_RESULT_MECHANIC,)
