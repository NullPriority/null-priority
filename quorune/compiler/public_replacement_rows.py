from __future__ import annotations

"""Retain raw spans while grouping independent and conditional spell clauses."""

from ..delayed_triggers import fixed_next_upkeep_payment_cost
from . import regex_working_set as re
from .ir_model import SourceSpan
from .oracle_source_text import without_ability_word_label
from .public_self_replacement_templates import normalize_public_replacement_text
from .tap_state_templates import COMBAT_PREVENTION_ATTACKERS_UNTAP_TEMPLATE
from .fixed_control_templates import TWO_CONTROLLER_CREATURE_TRANSFER_TEMPLATE


def _condition_then_independent_result(rows, source_name, compile_effect):
    """Keep the first sentence's condition off a separately owned second instruction."""
    if not 1 <= len(rows) <= 2:
        return None
    kicked = len(rows) == 2 and rows[1][1].startswith("If this spell was kicked, draw ")
    if rows[0][1].startswith("Surveil ") and " if you have no cards in hand. Then draw " in rows[0][1]:
        if len(rows) == 2 and not rows[1][1].startswith("Plot "):
            return None
        index = 0
        expected = ("fixed-resolution-public-condition-v1", "surveil", "draw-controller-v1")
    elif kicked:
        from ..kicker import compile_fixed_mana_kicker

        line, cost, span = rows[0]
        if compile_fixed_mana_kicker(material_line=cost, oracle_line=line, line_index=span.line - 1) is None:
            return None
        index = 1
        expected = ("fixed-kicked-spell-condition-v1", "draw", "public-query-damage-amount-v1")
    else:
        return None

    from ..native_rules import native

    line, material, span = rows[index]
    pair = native.split_fixed_effect_sentences(material)
    if pair is None or not line.startswith(material):
        return None
    first, last = pair
    if kicked:
        from ..rules.source_references import SourceReferenceSpec

        subject, _, amount = last.partition(" deals damage to target creature or planeswalker ")
        if amount != "equal to the number of cards in your hand." or not SourceReferenceSpec(source_name).matches(subject):
            return None
    body = last.removeprefix("Then ")
    condition, effects, schema, _ = compile_effect(first, card_name=source_name)
    if schema is not None or len(effects) != 1 or effects[0].get("op") != "apply_if_public_condition":
        return None
    children = effects[0].get("effects", ())
    if len(children) != 1:
        return None
    result, instructions, targets, _ = compile_effect(body, card_name=source_name)
    if len(instructions) != 1 or (condition, children[0].get("op"), result) != expected:
        return None
    if kicked != (targets is not None) or (targets is not None and targets.get("count") != 1):
        return None

    offset = len(material) - len(last)
    return [
        *rows[:index],
        (first, first, SourceSpan(span.start, span.start + len(first), span.line)),
        (line[offset:], body, SourceSpan(span.start + offset, span.end, span.line)),
        *rows[index + 1:],
    ]


def _damage_then_card_result(rows, source_name, compile_effect):
    """Split only the damage sentence, retaining a complete untargeted library procedure."""
    if not 1 <= len(rows) <= 2:
        return None
    line, material, span = rows[-1]
    if line != material or " damage to " not in material:
        return None
    if len(rows) == 2 and rows[0][1].startswith("This spell costs ") and material.endswith(" Draw a card."):
        expected = ("damage-fixed-target-controller-v1", "draw-controller-v1")
        damage = r"deals [1-9]\d* damage to target creature and [1-9]\d* damage to its controller\."
        result = r"Draw a card\."
    elif len(rows) == 1 and ". Look at the top two cards of your library." in material:
        expected = ("damage-optional-creature-v1", "fixed-library-selection-v1")
        damage = r"deals [1-9]\d* damage to up to one target creature\."
        result = (r"Look at the top two cards of your library\. Put one of those cards into your hand "
                  r"and the other on the bottom of your library\.")
    else:
        return None
    from ..rules.source_references import SourceReferenceSpec

    name = SourceReferenceSpec(source_name).regex_pattern
    match = re.fullmatch(rf"(?P<first>{name} {damage}) (?P<last>{result})", material, re.I)
    if match is None:
        return None
    first, last = match["first"], match["last"]
    initial = compile_effect(first, card_name=source_name)
    final = compile_effect(last, card_name=source_name)
    if (initial[0], final[0]) != expected or initial[2] is None or final[2] is not None:
        return None
    return [
        *rows[:-1],
        (first, first, SourceSpan(span.start, span.start + len(first), span.line)),
        (last, last, SourceSpan(span.start + match.start("last"), span.end, span.line)),
    ]


def public_replacement_material_rows(rows, *, oracle_text, source_name, compile_effect):
    if split := _damage_then_card_result(rows, source_name, compile_effect):
        return split
    if split := _condition_then_independent_result(rows, source_name, compile_effect):
        return split
    if len(rows) == 2 and rows[1][1].casefold().startswith("if x is "):
        from ..rules.announced_x_damage_protection import TEMPLATE as PROTECTED_DAMAGE_TEMPLATE

        first, second = rows
        combined = first[1] + " " + second[1]
        if compile_effect(combined, card_name=source_name)[0] == PROTECTED_DAMAGE_TEMPLATE:
            span = SourceSpan(first[2].start, second[2].end, first[2].line)
            return [(oracle_text[span.start:span.end], combined, span)]
    if len(rows) == 2 and rows[1][1].casefold().startswith("metalcraft"):
        from ..rules.redraw_history_damage import TEMPLATE as REDRAW_DAMAGE_TEMPLATE

        first, second = rows
        combined = first[1] + " " + second[1]
        if compile_effect(combined, card_name=source_name)[0] == REDRAW_DAMAGE_TEMPLATE:
            span = SourceSpan(first[2].start, second[2].end, first[2].line)
            return [(oracle_text[span.start:span.end], combined, span)]
    if len(rows) == 2 and rows[1][1].casefold() == "draw a card.":
        from ..rules.ferocious_keyword_append import SUBTYPE_PUMP_CANTRIP_TEMPLATE

        first, second = rows
        combined = first[1] + " " + second[1]
        if compile_effect(combined, card_name=source_name)[0] == SUBTYPE_PUMP_CANTRIP_TEMPLATE:
            span = SourceSpan(first[2].start, second[2].end, first[2].line)
            return [(oracle_text[span.start:span.end], combined, span)]
    if len(rows) == 2 and all(row[1].casefold().startswith("choose an opponent.") for row in rows):
        from .paired_token_creator_templates import PAIRED_TOKEN_TEMPLATE

        first, second = rows
        combined = first[1] + " " + second[1]
        if compile_effect(combined, card_name=source_name)[0] == PAIRED_TOKEN_TEMPLATE:
            span = SourceSpan(first[2].start, second[2].end, first[2].line)
            return [(oracle_text[span.start:span.end], combined, span)]
    return _compile_public_replacement_rows(compile_effect, oracle_text, rows, source_name)


def _merge_public_replacement_prefix(compile_effect, oracle_text, previous, row, source_name):
    material = row[1]
    lower = material.casefold()
    combined = previous[1] + " " + material
    if lower.startswith(("revolt — ", "revolt - ")):
        from ..rules.revolt_destruction import TEMPLATE as REVOLT_DESTRUCTION_TEMPLATE
        matched = compile_effect(combined, card_name=source_name)[0] == REVOLT_DESTRUCTION_TEMPLATE
    elif lower.endswith(", exile that creature."):
        from .resolution_condition_templates import CONTROLLED_ARTIFACT_TAP_EXILE_TEMPLATE
        matched = compile_effect(combined, card_name=source_name)[0] == CONTROLLED_ARTIFACT_TAP_EXILE_TEMPLATE
    elif lower.startswith("ferocious — that creature gains indestructible"):
        from .resolution_condition_templates import BLOCKER_PROTECTION_TEMPLATE
        matched = compile_effect(combined, card_name=source_name)[0] == BLOCKER_PROTECTION_TEMPLATE
    elif lower.startswith("exile ") and previous[1].casefold().startswith("exile all opponents"):
        from ..rules.opponents_graveyards_exile_cast import TEMPLATE
        from ..rules.spell_self_exile import SELF_EXILE
        matched = compile_effect(combined, card_name=source_name)[0] == f"{SELF_EXILE.template}+{TEMPLATE}"
    else:
        matched = False
    if not matched:
        return None
    span = SourceSpan(previous[2].start, row[2].end, previous[2].line)
    return (oracle_text[span.start:span.end], combined, span)


def _compile_public_replacement_rows(compile_effect, oracle_text, rows, source_name):
    result=[]
    for row in rows:
        material = row[1]
        if result and (merged := _merge_public_replacement_prefix(
            compile_effect, oracle_text, result[-1], row, source_name,
        )) is not None:
            result[-1] = merged
            continue

        if result and (
            material.casefold().startswith("ferocious — that creature also gains ")
            or material.casefold().startswith("spell mastery — if ")
            or material.casefold().startswith("fateful hour — if ")
            or material.casefold().startswith("infusion — if ")
            or material.casefold().startswith("delirium — if ")
        ):
            from ..rules.ferocious_keyword_append import (
                DELIRIUM_KEYWORD_TEMPLATE,
                FATEFUL_HOUR_KEYWORD_TEMPLATE,
                FEROCIOUS_KEYWORD_TEMPLATE,
                INFUSION_KEYWORD_TEMPLATE,
                SPELL_MASTERY_KEYWORD_TEMPLATE,
            )

            previous = result[-1]
            combined = previous[1] + " " + material
            if compile_effect(combined, card_name=source_name)[0] in (
                DELIRIUM_KEYWORD_TEMPLATE,
                FEROCIOUS_KEYWORD_TEMPLATE,
                SPELL_MASTERY_KEYWORD_TEMPLATE,
                FATEFUL_HOUR_KEYWORD_TEMPLATE,
                INFUSION_KEYWORD_TEMPLATE,
            ):
                span = SourceSpan(previous[2].start, row[2].end, previous[2].line)
                result[-1] = (oracle_text[span.start:span.end], combined, span)
                continue
        if result and material.casefold().startswith("exile ") and result[-1][1].casefold().endswith(
            ("phase out.", "no maximum hand size for the rest of the game."),
        ):
            from ..rules.announced_x_draw_replacement import TEMPLATE as ANNOUNCED_X_DRAW_REPLACEMENT_TEMPLATE
            from ..rules.next_personal_turn_protection import NEXT_PERSONAL_TURN_PROTECTION_TEMPLATE
            from ..rules.spell_self_exile import SELF_EXILE
            from ..rules.targeted_opponent_protection import TEMPLATE as TARGET_OPPONENT_TEMPLATE

            previous = result[-1]
            combined = previous[1] + " " + material
            templates = {f"{SELF_EXILE.template}+{body}" for body in
                         (NEXT_PERSONAL_TURN_PROTECTION_TEMPLATE, ANNOUNCED_X_DRAW_REPLACEMENT_TEMPLATE, TARGET_OPPONENT_TEMPLATE)}
            if compile_effect(combined, card_name=source_name)[0] in templates:
                span = SourceSpan(previous[2].start, row[2].end, previous[2].line)
                result[-1] = (oracle_text[span.start:span.end], combined, span)
                continue
        if result and material.casefold().startswith(("until your next turn, your opponents can't cast", "exile ")):
            from ..rules.airbend import TEMPLATE as AIRBEND_TEMPLATE
            from ..rules.spell_self_exile import SELF_EXILE

            previous = result[-1]
            if "airbend all other creatures" in previous[1].casefold():
                combined = previous[1] + " " + material
                if compile_effect(combined, card_name=source_name)[0] in {AIRBEND_TEMPLATE, f"{SELF_EXILE.template}+{AIRBEND_TEMPLATE}"}:
                    span = SourceSpan(previous[2].start, row[2].end, previous[2].line)
                    result[-1] = (oracle_text[span.start:span.end], combined, span)
                    continue
        if result and material.casefold().replace("’", "'") == "you draw a card at the beginning of the next turn's upkeep.":
            from .stack_counter_followup import STACK_NEXT_TURN_DRAW_PAIR_TEMPLATE

            previous = result[-1]
            combined = previous[1] + " " + material
            if compile_effect(combined, card_name=source_name)[0] == STACK_NEXT_TURN_DRAW_PAIR_TEMPLATE:
                span = SourceSpan(previous[2].start, row[2].end, previous[2].line)
                result[-1] = (oracle_text[span.start:span.end], combined, span)
                continue
        if result and material.casefold().replace("’", "'") == "draw a card at the beginning of the next turn's upkeep.":
            from ..target_library_inspection_model import TARGET_LIBRARY_ORDER_TEMPLATE

            previous = result[-1]
            combined = previous[1] + " " + material
            if compile_effect(combined, card_name=source_name)[0] == TARGET_LIBRARY_ORDER_TEMPLATE:
                span = SourceSpan(previous[2].start, row[2].end, previous[2].line)
                result[-1] = (oracle_text[span.start:span.end], combined, span)
                continue
        if result and material.casefold().startswith("at the beginning of your next upkeep, pay "):
            previous = result[-1]
            combined = previous[1] + " " + material
            compiled = compile_effect(combined, card_name=source_name)
            if (compiled[0] == "fixed-effect-clause-sequence-v1"
                    and len(compiled[1]) == 2 and fixed_next_upkeep_payment_cost(compiled[1][1]) is not None):
                span = SourceSpan(previous[2].start, row[2].end, previous[2].line)
                result[-1] = (oracle_text[span.start:span.end], combined, span)
                continue
        if len(result) >= 2 and material.casefold() == "those creatures gain haste until end of turn.":
            initial, transfer = result[-2:]
            combined = " ".join((initial[1], transfer[1], material))
            if compile_effect(combined, card_name=source_name)[0] == TWO_CONTROLLER_CREATURE_TRANSFER_TEMPLATE:
                span = SourceSpan(initial[2].start, row[2].end, initial[2].line)
                result[-2:] = [(oracle_text[span.start:span.end], combined, span)]
                continue
        has_instead = bool(result and re.search(r"\binstead\b", material, re.I))
        void_cond = not has_instead and material.casefold().startswith(("void — if ", "void - if "))
        tail = without_ability_word_label(material) if void_cond or "Then if " in material else None
        ordered = tail is not None and (void_cond or tail.startswith("Then if "))
        attacking_untap = material.casefold().startswith("each attacking creature ")
        if not result or not (ordered or attacking_untap or has_instead):
            result.append(row)
            continue
        previous = result[-1]
        if ordered:
            combined = previous[1] + " " + tail
            templates = {"fixed-resolution-public-condition-v1"}
        elif attacking_untap:
            combined = previous[1] + " " + material
            templates = {COMBAT_PREVENTION_ATTACKERS_UNTAP_TEMPLATE}
        else:
            combined = normalize_public_replacement_text(previous[1] + " " + material)
            templates = {
                "fixed-public-self-replacement-v1", "public-same-target-self-replacement-v1",
                "public-source-self-replacement-v1",
                "current-target-self-replacement-v1",
                "owned-graveyard-play-exile-turn-v1",
            }
        compiled = compile_effect(combined, card_name=source_name)
        if compiled[0] not in templates:
            result.append(row)
            continue
        span=SourceSpan(previous[2].start,row[2].end,previous[2].line)
        result[-1]=(oracle_text[span.start:span.end],combined,span)
    return result
