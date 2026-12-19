from __future__ import annotations

"""Closed Oracle lowering for fixed life-gain and life-loss effects."""

from dataclasses import dataclass
from . import regex_working_set as re
from ..native_rules import native
from typing import Any, Mapping

from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number


LIFE_MECHANIC = "cr-119-life"
_LIFE_OPERATION = "life"

_DOUBLE_CONTROLLER_LIFE_GAIN = re.compile(
    r"^If you would gain life, you gain twice that much life instead\.?$",
    re.IGNORECASE,
)
_DOUBLE_CONTROLLER_LOW_LIFE_GAIN = re.compile(
    r"^If you would gain life while you have 5 or less life, you gain twice that much life instead\.?$",
    re.IGNORECASE,
)

_PLUS_CONTROLLER_LIFE_GAIN = re.compile(
    rf"^If you would gain life, you gain that much life plus (?P<amount>{FIXED_COUNT_PATTERN}) instead\.?$",
    re.IGNORECASE,
)


def static_life_gain_prohibition_handler(text):
    if re.fullmatch(
        r"Players can['’]t pay life to cast spells or to activate abilities that aren['’]t mana abilities\.?",
        text.strip(),
        re.I,
    ):
        from ..rules.cast_activation_life_prohibition import (
            CAST_ACTIVATE_LIFE_PROHIBITION_CAPABILITY,
            CAST_ACTIVATE_LIFE_PROHIBITION_TEMPLATE,
            cast_activate_life_prohibition_descriptor,
        )

        return (
            CAST_ACTIVATE_LIFE_PROHIBITION_TEMPLATE,
            cast_activate_life_prohibition_descriptor(),
            CAST_ACTIVATE_LIFE_PROHIBITION_CAPABILITY,
        )
    if re.fullmatch(r"Your life total can['’]t change\.?", text.strip(), re.I):
        from ..life_gain_permission import LIFE_TOTAL_PROHIBITION_CAPABILITY, life_total_prohibition_descriptor

        return "static-controller-life-total-prohibition-v1", life_total_prohibition_descriptor(), LIFE_TOTAL_PROHIBITION_CAPABILITY
    from ..life_gain_permission import (FixedLifeGainProhibitionSpec,LIFE_GAIN_PROHIBITION_CAPABILITY,
        LIFE_GAIN_PROHIBITION_HANDLER,LIFE_GAIN_PROHIBITION_EVENT)
    match = re.fullmatch(r"(?P<players>Players|Your opponents) can't gain life\.?",text.strip(),re.I)
    if match is None:
        return None
    relation = 'any' if match['players'].casefold() == 'players' else 'opponent'
    return (f'static-life-gain-prohibition-{relation}-v1',
        {'handler_id':LIFE_GAIN_PROHIBITION_HANDLER,'schema_version':1,'event':LIFE_GAIN_PROHIBITION_EVENT,
         'condition':FixedLifeGainProhibitionSpec(relation).to_dict()},LIFE_GAIN_PROHIBITION_CAPABILITY)


def static_opponent_life_gain_to_loss_handler(text: str) -> tuple[str, Mapping[str, Any], str] | None:
    if re.fullmatch(r"If an opponent would gain life, that player loses that much life instead\.", text, re.I) is None:
        return None

    from ..semantic_runtime.life_replacements import (
        OPPONENT_LIFE_GAIN_TO_LOSS_CAPABILITY,
        OPPONENT_LIFE_GAIN_TO_LOSS_HANDLER_ID,
    )

    return (
        "life-gain-to-equal-loss-opponent-static-v1",
        {"handler_id": OPPONENT_LIFE_GAIN_TO_LOSS_HANDLER_ID, "schema_version": 1, "event": "life.change"},
        OPPONENT_LIFE_GAIN_TO_LOSS_CAPABILITY,
    )


def static_all_life_gain_zero_handler(text: str) -> tuple[str, Mapping[str, Any], str] | None:
    if re.fullmatch(r"If a player would gain life, that player gains no life instead\.", text, re.I) is None:
        return None
    from ..semantic_runtime.life_replacements import ALL_LIFE_GAIN_ZERO_HANDLER_ID

    return (
        "life-gain-all-to-zero-static-v1",
        {"handler_id": ALL_LIFE_GAIN_ZERO_HANDLER_ID, "schema_version": 1, "event": "life.change",
         "condition": {"affected_player_relation": "any"}, "modification": {"multiplier": 0}},
        "life.gain.replacement.static_multiplier",
    )


def static_life_handler(
    text: str,
) -> tuple[str, Mapping[str, Any], str] | None:
    """Lower one closed static life-change replacement wording family."""

    if native.own_turn_opponent_life_loss_clause(" ".join(text.casefold().split())):
        from ..semantic_runtime.life_replacements import (
            OPPONENT_LIFE_LOSS_MULTIPLIER_CAPABILITY, OPPONENT_LIFE_LOSS_MULTIPLIER_HANDLER_ID,
        )

        return ("own-turn-opponent-life-loss-multiplier-v1",
                {"handler_id": OPPONENT_LIFE_LOSS_MULTIPLIER_HANDLER_ID, "schema_version": 1, "event": "life.change"},
                OPPONENT_LIFE_LOSS_MULTIPLIER_CAPABILITY)

    addition = _PLUS_CONTROLLER_LIFE_GAIN.fullmatch(text)
    if addition is not None:
        amount = fixed_number(addition["amount"])
        if amount <= 0:
            return None
        return (
            "life-gain-fixed-addition-controller-static-v1",
            {
                "handler_id": "replacement.life.gain.addition.v1",
                "schema_version": 1,
                "event": "life.change",
                "condition": {"affected_player_relation": "source_controller"},
                "modification": {"addition": amount},
            },
            "life.gain.replacement.static_addition",
        )
    if _DOUBLE_CONTROLLER_LOW_LIFE_GAIN.fullmatch(text) is not None:
        from ..semantic_runtime.life_replacements import (
            LOW_LIFE_GAIN_MULTIPLIER_CAPABILITY,
            LOW_LIFE_GAIN_MULTIPLIER_HANDLER_ID,
        )

        return _life_gain_multiplier_template(
            "life-gain-double-controller-five-or-less-static-v1",
            LOW_LIFE_GAIN_MULTIPLIER_HANDLER_ID,
            LOW_LIFE_GAIN_MULTIPLIER_CAPABILITY,
        )
    if _DOUBLE_CONTROLLER_LIFE_GAIN.fullmatch(text) is None:
        return None
    return _life_gain_multiplier_template(
        "life-gain-double-controller-static-v1",
        "replacement.life.gain.multiplier.v1",
        "life.gain.replacement.static_multiplier",
    )


def _life_gain_multiplier_template(template_id, handler_id, capability):
    return (
        template_id,
        {
            "handler_id": handler_id,
            "schema_version": 1,
            "event": "life.change",
            "condition": {"affected_player_relation": "source_controller"},
            "modification": {"multiplier": 2},
        },
        capability,
    )


@dataclass(frozen=True, slots=True)
class FixedLifeEffectTemplate:
    template_id: str
    effect: Mapping[str, Any]
    target_schema: Mapping[str, Any] | None = None
    mechanic_ids: tuple[str, ...] = (LIFE_MECHANIC,)

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        Mapping[str, Any] | None,
        tuple[str, ...],
    ]:
        return (
            self.template_id,
            (self.effect,),
            self.target_schema,
            self.mechanic_ids,
        )


def _player_target_schema(relation: str) -> dict[str, Any]:
    if relation not in {"any", "opponent"}:
        raise ValueError("Life-change player relation is unsupported")
    return {
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": relation,
        "count": 1,
    }


def _public_actual_life_transfer_template(text,source_name):
    if source_name is None:return None
    match=re.fullmatch(r'each opponent loses (?:X life, where X is (?P<declared>[^.]+)|life equal to (?P<direct>[^.]+))\. (?:Then )?You gain life equal to the life lost this way\.?',text,re.I)
    if match is None:return None
    from .live_battlefield_quantities import resolution_quantity
    from ..characteristic_fragments import CharacteristicQuantityScope,CharacteristicQuantitySpec
    from ..query_effect_amount_model import PublicQueryAmountSpec
    from ..rules.actual_life_transfer import ACTUAL_LIFE_TRANSFER_OPERATION
    quantity=resolution_quantity(match['declared'] or match['direct'],source_name=source_name,complete_value=True)
    if (not isinstance(quantity,CharacteristicQuantitySpec) or quantity.scope is not CharacteristicQuantityScope.CONTROLLER_ZONE
            or quantity.query is None or quantity.query.zones!=('battlefield',)):return None
    return FixedLifeEffectTemplate(template_id='actual-opponent-public-life-transfer-v1',
        effect={'op':ACTUAL_LIFE_TRANSFER_OPERATION,'schema_version':1,'player':'$controller',
            'amount':PublicQueryAmountSpec(quantity).to_dict()},
        mechanic_ids=(LIFE_MECHANIC,'public-query-effect-amount'))


def fixed_actual_life_transfer_template(text: str,*,source_name=None):
    from ..rules.actual_life_transfer import ACTUAL_LIFE_TRANSFER_OPERATION
    match=re.fullmatch(rf'each (?:opponent|other player) loses (?P<count>{FIXED_COUNT_PATTERN}) life(?:, then|\.(?: Then)?) you gain life equal to the life lost this way\.?',text,re.I)
    if match is None:return _public_actual_life_transfer_template(text,source_name)
    count=fixed_number(match['count'])
    if count<=0:return None
    return FixedLifeEffectTemplate(template_id='actual-opponent-life-transfer-v1',
        effect={'op':ACTUAL_LIFE_TRANSFER_OPERATION,'schema_version':1,'player':'$controller','amount':count},
        mechanic_ids=(LIFE_MECHANIC,))


PLAYER_HISTORY_LIFE_LOSS_TEMPLATE = "fixed-player-history-life-loss-v1"


def _temporary_opponent_life_gain_template(normalized):
    if not re.fullmatch(r"Your opponents can['’]t gain life this turn[.]?", normalized, re.I):
        return None
    from ..life_gain_permission import temporary_opponent_life_gain_effect

    return FixedLifeEffectTemplate(
        template_id="temporary-opponent-life-gain-prohibition-v1",
        effect=temporary_opponent_life_gain_effect(), mechanic_ids=(LIFE_MECHANIC,),
    )


def fixed_life_effect_template(
    text: str,
    *,source_name: str | None=None,
) -> FixedLifeEffectTemplate | None:
    """Lower closed fixed controller, target-player, and opponent changes."""

    normalized = " ".join(text.strip().split())
    from .public_life_gain_scopes import fixed_public_life_gain_template
    public_rule = fixed_public_life_gain_template(normalized) or _temporary_opponent_life_gain_template(normalized)
    if public_rule is not None:return public_rule
    from .life_total_setting_templates import life_total_setting_template
    setting=life_total_setting_template(normalized)
    if setting is not None:return setting
    actual=fixed_actual_life_transfer_template(normalized,source_name=source_name)
    if actual is not None:return actual
    match = re.fullmatch(
        rf"target opponent loses (?P<count>{FIXED_COUNT_PATTERN}) life "
        rf"and you gain (?P<gain>{FIXED_COUNT_PATTERN}) life\.?",
        normalized,
        re.IGNORECASE,
    )
    if match:
        count = fixed_number(match.group("count"))
        gain = fixed_number(match.group("gain"))
        if count <= 0 or gain != count:
            return None
        return FixedLifeEffectTemplate(
            template_id="drain-target-opponent-v1",
            effect={
                "op": "drain_opponent",
                "target": "$target.0",
                "amount": count,
            },
            target_schema=_player_target_schema("opponent"),
            mechanic_ids=(LIFE_MECHANIC, "cr-115-targets"),
        )
    match = re.fullmatch(
        rf"each opponent loses (?P<count>{FIXED_COUNT_PATTERN}) life "
        rf"and you gain (?P<gain>{FIXED_COUNT_PATTERN}) life\.?",
        normalized,
        re.IGNORECASE,
    )
    if match:
        count = fixed_number(match.group("count"))
        gain = fixed_number(match.group("gain"))
        if count <= 0 or gain != count:
            return None
        return FixedLifeEffectTemplate(
            template_id="drain-each-opponent-v1",
            effect={"op": "drain_each_opponent", "amount": count},
            mechanic_ids=(
                LIFE_MECHANIC,
                "cr-101-the-magic-golden-rules",
            ),
        )
    historical = re.fullmatch(
        r"Target player (?P<condition>who lost life this turn|dealt damage by this creature this turn)"
        r" loses (?:1|one) life[.]?", normalized, re.IGNORECASE,
    )
    if historical is not None:
        from ..target_history import PLAYER_HISTORY_FIELD, TargetPlayerHistoryKind, TargetPlayerHistorySpec

        kind = (TargetPlayerHistoryKind.LOST_LIFE if historical["condition"].casefold().startswith("who lost")
                else TargetPlayerHistoryKind.DAMAGED_BY_SOURCE)
        return FixedLifeEffectTemplate(
            template_id=PLAYER_HISTORY_LIFE_LOSS_TEMPLATE,
            effect={"op": "lose_life", "player": "$target.0", "amount": 1},
            target_schema={**_player_target_schema("any"), PLAYER_HISTORY_FIELD: TargetPlayerHistorySpec(kind).to_dict()},
            mechanic_ids=(LIFE_MECHANIC, "cr-115-targets"),
        )
    match = re.fullmatch(
        rf"target (?P<relation>player|opponent) loses "
        rf"(?P<count>{FIXED_COUNT_PATTERN}) life\.?",
        normalized,
        re.IGNORECASE,
    )
    if match:
        count = fixed_number(match.group("count"))
        if count <= 0:
            return None
        relation = match.group("relation").casefold()
        return FixedLifeEffectTemplate(
            template_id=f"lose-life-target-{relation}-v1",
            effect={
                "op": "lose_life",
                "player": "$target.0",
                "amount": count,
            },
            target_schema=_player_target_schema(
                "opponent" if relation == "opponent" else "any"
            ),
            mechanic_ids=(LIFE_MECHANIC, "cr-115-targets"),
        )
    match = re.fullmatch(
        rf"(?:you )?gain (?P<count>{FIXED_COUNT_PATTERN}) life\.?",
        normalized,
        re.IGNORECASE,
    )
    if match:
        count = fixed_number(match.group("count"))
        if count <= 0:
            return None
        return FixedLifeEffectTemplate(
            template_id="gain-life-controller-v1",
            effect={
                "op": _LIFE_OPERATION,
                "player": "$controller",
                "delta": count,
            },
        )
    match = re.fullmatch(
        rf"(?:you )?lose (?P<count>{FIXED_COUNT_PATTERN}) life\.?",
        normalized,
        re.IGNORECASE,
    )
    if match:
        count = fixed_number(match.group("count"))
        if count <= 0:
            return None
        return FixedLifeEffectTemplate(
            template_id="lose-life-controller-v1",
            effect={
                "op": "lose_life",
                "player": "$controller",
                "amount": count,
            },
        )
    match = re.fullmatch(
        rf"each (?P<relation>opponent|other player|player) loses (?P<count>{FIXED_COUNT_PATTERN}) life\.?",
        normalized,
        re.IGNORECASE,
    )
    if match:
        count = fixed_number(match.group("count"))
        if count <= 0:
            return None
        all_players = match.group("relation").casefold() == "player"
        return FixedLifeEffectTemplate(
            template_id="lose-life-each-player-v1" if all_players else "lose-life-each-opponent-v1",
            effect={
                "op": "lose_life" if all_players else "lose_life_each_opponent",
                **({"scope": "all_active_players"} if all_players else {}),
                "amount": count,
            },
            mechanic_ids=(
                LIFE_MECHANIC,
                "cr-101-the-magic-golden-rules",
            ),
        )
    return None


__all__ = [
    "LIFE_MECHANIC",
    "FixedLifeEffectTemplate",
    "fixed_life_effect_template",
    "static_life_handler",
]
