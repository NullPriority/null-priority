from __future__ import annotations

"""Closed fixed symbol bundles through the existing resolution mana owner."""

from collections import Counter
from . import regex_working_set as re
from ..abilities import _mana_spend_restriction
from ..mana_spend_rules import NONCAST_MANA_PAYMENT_RESTRICTION

from ..resolution_conditions import FIXED_RESOLUTION_MANA_MECHANIC
FIXED_RESOLUTION_MANA_CAPABILITY = 'mana.production.fixed_resolution'


def fixed_resolution_mana_effect_template(text: str):
    from ..rules.turn_retained_resolution_mana import PRINTED_EFFECT, effect

    restricted = re.fullmatch(
        r"Add (two|four) mana in any combination of colors\. Spend this mana only to cast Dragon spells\.",
        " ".join(text.split()), re.I,
    )
    if restricted:
        from .fixed_numbers import fixed_number
        from ..resolution_mana_model import DRAGON_SPELL_MANA, ResolutionManaChoiceSpec

        spec = ResolutionManaChoiceSpec("combination", fixed_number(restricted[1].casefold()),
                                        spend_restriction=DRAGON_SPELL_MANA)
        return "fixed-restricted-resolution-mana-choice-v6", (spec.effect(),), None, (FIXED_RESOLUTION_MANA_MECHANIC,)
    if " ".join(text.replace("’", "'").split()).casefold() == PRINTED_EFFECT:
        return "fixed-turn-retained-red-mana-v1", (effect(),), None, (FIXED_RESOLUTION_MANA_MECHANIC,)
    if text.strip().removesuffix(".").casefold() == "add {r} or {g}":
        from ..resolution_mana_model import ResolutionManaChoiceSpec

        spec = ResolutionManaChoiceSpec("one_color", 1, ("G", "R"))
        return "fixed-resolution-mana-choice-v5", (spec.effect(),), None, (FIXED_RESOLUTION_MANA_MECHANIC,)
    choice=re.fullmatch(r'Add (?P<amount>one|two|three|four|five|six|seven|eight|nine|ten|[1-9][0-9]*) mana (?P<selection>of any (?:one )?color|in any combination of colors)\.?',text.strip(),re.I)
    if choice is not None:
        from .fixed_numbers import fixed_number
        from ..resolution_mana_model import ResolutionManaChoiceSpec
        amount=fixed_number(choice['amount'])
        if amount is None or not 1<=amount<=10:return None
        spec=ResolutionManaChoiceSpec('combination' if choice['selection'].casefold().startswith('in ') else 'one_color',amount)
        return 'fixed-resolution-mana-choice-v2',(spec.effect(),),None,(FIXED_RESOLUTION_MANA_MECHANIC,)
    restriction = None
    noncast = re.fullmatch(r"(?P<body>Add (?:\{[WUBRGC]\})+)\. This mana can['’]t be spent to cast spells\.",
                           text.strip(), re.I)
    if noncast is not None:
        text = noncast['body']
        restriction = NONCAST_MANA_PAYMENT_RESTRICTION
    elif '. Spend this mana only to ' in text:
        body, _tail = text.split('. Spend this mana only to ', 1)
        restriction = _mana_spend_restriction(text)
        if restriction is None:
            return None
        text = body + '.'
    counted = re.fullmatch(
        r'Add (?P<amount>one|two|three|four|five|six|seven|eight|nine|ten|[1-9][0-9]*) '
        r'\{(?P<color>[WUBRGC])\}\.?',
        text.strip(),
        re.I,
    )
    if counted is not None:
        from .fixed_numbers import fixed_number

        amount = fixed_number(counted['amount'])
        if amount is None or not 1 <= amount <= 10:
            return None
        effect = {
            'op': 'mana', 'player': '$controller', 'color': counted['color'].upper(),
            'amount': amount, 'source': '$source',
            **({'spend_restriction': restriction} if restriction else {}),
        }
        return 'fixed-resolution-mana-bundle-v1', (effect,), None, (FIXED_RESOLUTION_MANA_MECHANIC,)
    match = re.fullmatch(r'Add (?P<symbols>(?:\{[WUBRGC]\})+)\.?', text.strip(), re.I)
    if match is None:
        return None
    symbols = re.findall(r'\{([WUBRGC])\}', match['symbols'].upper())
    if not 1 <= len(symbols) <= 10:
        return None
    counts = Counter(symbols)
    effects = tuple(
        {
            'op': 'mana', 'player': '$controller', 'color': color,
            'amount': counts[color], 'source': '$source',
            **({'spend_restriction': restriction} if restriction else {}),
        }
        for color in 'WUBRGC' if counts[color]
    )
    return 'fixed-resolution-mana-bundle-v1', effects, None, (FIXED_RESOLUTION_MANA_MECHANIC,)


def retained_event_mana_result(body, event, condition):
    if "mana as steps and phases end" not in body.casefold():
        return None
    from ..rules.turn_retained_resolution_mana import retained_event_mana

    printed = " ".join(body.replace("’", "'").split()).casefold()
    suffix = ". until end of turn, you don't lose this mana as steps and phases end."
    if printed.endswith(suffix):
        from ..rules.turn_retained_resolution_mana import retained_choice_mode
        from ..resolution_mana_model import RetainedColorChoice

        mode = retained_choice_mode(event, condition)
        if mode == "attack" and printed.removesuffix(suffix) == (
            "add x mana in any combination of colors, where x is the total power of attacking creatures. "
            "spend this mana only to cast spells"
        ):
            return ("turn-retained-color-choice-v1", (RetainedColorChoice.printed("attacking_power").effect(),),
                    None, (FIXED_RESOLUTION_MANA_MECHANIC,))
        if mode and printed.removesuffix(suffix) == {
            "attack": "add one mana of any color",
            "face_up": "add two mana of any one color",
            "combat_damage": "add that much mana of any one color",
        }[mode]:
            return ("turn-retained-color-choice-v1", (RetainedColorChoice.printed(mode).effect(),),
                    None, (FIXED_RESOLUTION_MANA_MECHANIC,))
    if (printed == "add {c} for each artifact you control. this mana can't be spent to cast nonartifact spells. "
                   "until end of turn, you don't lose this mana as steps and phases end."
            and event == "step.begin" and (rule := retained_event_mana(event, condition))
            and rule["player"] == "$controller"):
        from ..rules.turn_retained_resolution_mana import artifact_upkeep_mana

        return ("fixed-upkeep-retained-artifact-count-v1", (artifact_upkeep_mana(),), None,
                ("public-quantity-mana", "public-query-effect-amount"))
    bundle = {
        "add {g}. until end of turn, you don't lose this mana as steps and phases end.": ("G", 1, "$controller"),
        "that player adds {g}{g}{g}. until end of turn, they don't lose this mana as steps and phases end.":
            ("G", 3, "$context.player"),
        "add eight {c}. until end of turn, you don't lose this mana as steps and phases end.": ("C", 8, "$controller"),
    }.get(printed)
    if bundle is None:
        return None
    result = retained_event_mana(event, condition)
    if result is None or (result["color"], result["amount"], result["player"]) != bundle:
        return None
    return "retained-upkeep-or-death-mana-v1", (result,), None, (FIXED_RESOLUTION_MANA_MECHANIC,)


def source_attack_turn_retained_mana_result(binding, body):
    from ..replacement.immutable import thaw_value
    from ..rules.turn_retained_resolution_mana import (
        ATTACK_EVENT_CONDITION, ATTACK_LIFE_MECHANIC, ATTACK_LIFE_PRINTED_EFFECT,
        ATTACK_PRINTED_EFFECT, attack_effects, attack_life_effects,
    )

    if ((binding.event.value, binding.active_zone) != ("creature.attacks", "battlefield")
            or binding.variant not in {"source_attacks", "public_attack_this_vehicle"}
            or thaw_value(binding.event_condition) != ATTACK_EVENT_CONDITION or body != binding.body):
        return None
    printed = " ".join(body.replace("’", "'").split()).casefold()
    if printed == ATTACK_LIFE_PRINTED_EFFECT:
        return ("fixed-source-attack-retained-mana-and-life-v1", attack_life_effects(), None,
                (FIXED_RESOLUTION_MANA_MECHANIC, ATTACK_LIFE_MECHANIC, "cr-119-life"))
    if printed == ATTACK_PRINTED_EFFECT:
        return ("fixed-source-attack-turn-retained-mana-v1", attack_effects(), None, (FIXED_RESOLUTION_MANA_MECHANIC,))
    return None


def _player_attack_mana_amount(text):
    from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number

    match = re.fullmatch(
        rf"Add (?P<amount>{FIXED_COUNT_PATTERN}|[1-9][0-9]*) \{{R\}}\. "
        r"Until end of combat, you don['’]t lose this mana as steps end\.",
        " ".join(text.split()), re.IGNORECASE,
    )
    if match is None:
        return None
    amount = fixed_number(match["amount"])
    return amount if 1 <= amount <= 10 else None


def player_attack_combat_mana_binding(text):
    from ..rules.attack_declaration_mana import DEPENDENCIES, EVENT, TEMPLATE, VARIANT
    from .fixed_public_event_trigger_bindings import _spec

    match = re.fullmatch(r"Whenever a player attacks, (?P<body>.+)", text, re.IGNORECASE)
    if match is None or _player_attack_mana_amount(match["body"]) is None:
        return None
    return _spec(EVENT, VARIANT, match["body"], TEMPLATE, "trigger-event-normalized-public-action",
                 condition=None, capabilities=DEPENDENCIES)


def player_attack_combat_mana_result(binding, body):
    from ..rules.attack_declaration_mana import EVENT, TEMPLATE, VARIANT, effect

    if (binding.event.value, binding.variant, binding.active_zone) != (EVENT, VARIANT, "battlefield") or body != binding.body:
        return None
    amount = _player_attack_mana_amount(body)
    return (TEMPLATE, (effect(amount),), None, (FIXED_RESOLUTION_MANA_MECHANIC,)) if amount is not None else None
