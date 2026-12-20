"""Bind an attack instruction's X to the controller's declaration history."""

_SUFFIX = ", where x is the number of opponents you attacked this turn."
_ACCESS = " until the end of your next turn, you may play those cards."


def battle_target_result(*, goad):
    from .quantified_counter_targets import quantified_counter_target_template
    from ..goad_instruction import GOAD_MECHANIC
    from ..rules.opponents_attacked import OpponentsAttacked

    subject = "creatures" if goad else "creatures you control"
    _, effects, schema, mechanics = quantified_counter_target_template(
        f"Put a +1/+1 counter on each of any number of target {subject}."
    )
    if goad:
        effects = ({"op": "goad", "cards": "$targets", "attack_history_targets": 1},)
        mechanics = (GOAD_MECHANIC, "cr-115-targets", "any-number-target-set")
    return ("attack-history-targets-v1", effects,
            {**schema, "attack_limit": OpponentsAttacked().to_dict()}, mechanics)


def attack_amount_result(binding, body, *, card_name, effect_template):
    from .declared_effect_amounts import declared_effect_amount_template

    if binding.event.value != "creature.attacks" or binding.active_zone != "battlefield":
        return None
    normalized = " ".join(body.split()).casefold()
    if binding.variant == "controller_attack_batch" and normalized == (
        "surveil x, where x is the number of opponents being attacked."
    ):
        def fixed_surveil(text):
            return effect_template(text.rstrip(".") + ".", card_name=card_name)

        return declared_effect_amount_template(
            "Surveil X, where X is the number of opponents being attacked.",
            source_name=card_name, compile_fixed=fixed_surveil, being_attacked=True,
        )
    if binding.variant == "controller_attack_batch" and normalized == (
        "put a +1/+1 counter on each of up to x target creatures you control" + _SUFFIX
    ):
        return battle_target_result(goad=False)
    if binding.variant == "source_attacks" and normalized == "goad up to x target creatures" + _SUFFIX:
        return battle_target_result(goad=True)
    tail = ""
    if binding.variant == "controller_attack_batch" and normalized == (
        "exile the top x cards of your library" + _SUFFIX + _ACCESS
    ):
        tail = _ACCESS
        normalized = normalized.removesuffix(tail)
    elif binding.variant != "source_attacks" or normalized not in {
        "you draw x cards and lose x life" + _SUFFIX,
        "creatures you control get +x/+x until end of turn" + _SUFFIX,
    }:
        return None

    def fixed(text):
        return effect_template(text.rstrip(".") + "." + tail, card_name=card_name)

    return declared_effect_amount_template(
        normalized.replace(" x ", " X ").replace("+x/+x", "+X/+X"),
        source_name=card_name, compile_fixed=fixed, attack_history=True,
    )
