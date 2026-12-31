from __future__ import annotations

"""Closed printed-order sequences of independently typed effect clauses."""

from copy import deepcopy
from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Callable, Mapping
from .effect_template_result import CompiledEffectTemplate


FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC = "fixed-effect-clause-sequence"
FIXED_PROLIFERATE_SEQUENCE_TEMPLATE = "fixed-proliferate-sequence-v1"
SOURCE_CHARACTERISTIC_TAP_TEMPLATE = 'fixed-source-characteristic-tap-sequence-v1'
TAP_SOURCE_CHARACTERISTIC_TEMPLATE = 'fixed-tap-source-characteristic-sequence-v1'
DAMAGE_ATTACK_REQUIREMENT_TEMPLATE = "fixed-source-damage-then-attack-requirement-v1"
_DAMAGE_ATTACK_REQUIREMENT = re.compile(
    r"(?P<damage>This artifact deals [1-9][0-9]* damage to target creature\.) "
    r"That creature attacks this turn if able\.?$", re.I,
)
_SEQUENTIAL_SACRIFICE = re.compile(
    r"^(?P<subject>Each (?:player|opponent|other player)) (?P<first>sacrifices [^,]+), "
    r"then (?P<second>sacrifices .+?)\.?$",
    re.I,
)
_SHARED_UNTIL_END_OF_TURN = re.compile(
    r"^Until end of turn, (?P<first>[^.,]+) and (?P<second>[^.,]+)\.$",
    re.I,
)

ClauseCompiler = Callable[[str], CompiledEffectTemplate]


_FIXED_UPKEEP_PAYMENT = re.compile(
    r"(?P<body>.+\.) At the beginning of your next upkeep, pay "
    r"(?P<cost>(?:\{[1-9][0-9]*\})?(?:\{[WUBRGC]\})+)\. "
    r"If you don['’]t, you lose the game\.",
    re.IGNORECASE,
)


def _fixed_upkeep_payment_clauses(text, compile_clause):
    match = _FIXED_UPKEEP_PAYMENT.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    from ..delayed_triggers import fixed_next_upkeep_payment_effect
    from ..fixed_mana_model import fixed_mana_variants

    cost, = fixed_mana_variants(match["cost"].upper())
    payment = fixed_next_upkeep_payment_effect({key: amount for key, amount in cost.items() if amount})
    return (compile_clause(match["body"]),
            ("fixed-own-upkeep-payment-v1", (payment,), None, ("cr-603-handling-triggered-abilities",)))


def _source_counter_and_self_prevention_clauses(text, compile_clause, source_name):
    match = re.fullmatch(
        r"Put a (?P<counter>[+-]\d+/[+-]\d+) counter on (?P<source>.+?) "
        r"and prevent all damage that would be dealt to (?:it|this creature) this turn\.?",
        " ".join(text.strip().split()),
        re.IGNORECASE,
    )
    if match is None:
        return None
    from ..rules.source_references import SourceReferenceSpec

    subject = match["source"].strip()
    if subject.casefold() != "this creature" and not (
        source_name and SourceReferenceSpec(source_name).matches(subject)
    ):
        return None
    return (
        compile_clause(f"Put a {match['counter']} counter on this creature."),
        compile_clause("Prevent all damage that would be dealt to this creature this turn."),
    )


def _source_counter_and_source_action_clauses(text, compile_clause, source_name):
    match = re.fullmatch(
        r"Put (?P<count>a|one|two|three|four|[1-9][0-9]*) "
        r"(?P<counter>[+-]\d+/[+-]\d+) (?P<noun>counters?) on (?P<source>.+?)\. "
        r"(?:It|He|She|They) (?P<action>(?:deals|fights) [^.]+\.)",
        " ".join(text.strip().split()),
        re.IGNORECASE,
    )
    if match is None:
        return None
    from ..rules.source_references import SourceReferenceSpec

    subject = match["source"].strip()
    if subject.casefold() != "this creature" and not (
        source_name and SourceReferenceSpec(source_name).matches(subject)
    ):
        return None
    return (
        compile_clause(f"Put {match['count']} {match['counter']} {match['noun']} on this creature."),
        compile_clause(f"This creature {match['action']}"),
    )


def _source_and_subtype_hand_pump_clauses(text, compile_clause, source_name):
    normalized = " ".join(text.casefold().split())
    if not source_name or " you control each get +x/+x " not in normalized:
        return None
    from ..native_rules import native
    source_and_controlled_subtype_hand_pump_parts = native.source_and_controlled_subtype_hand_pump_parts
    from ..creature_subtypes import canonical_creature_subtype_surface
    from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type

    parts = source_and_controlled_subtype_hand_pump_parts(normalized)
    if parts is None:
        return None
    source, group = parts
    if source_self_permanent_type(source) is None and not SourceReferenceSpec(source_name).matches(source):
        return None
    subtype = canonical_creature_subtype_surface(group)
    if subtype is None:
        return None
    result = "+X/+X until end of turn, where X is the number of cards in your hand."
    first = compile_clause(f"This creature gets {result}")
    second = compile_clause(f"Other {group} you control get {result}")
    if first[0] is None or second[0] is None or len(first[1]) != 1 or len(second[1]) != 1:
        return None
    source_effect, = first[1]
    subtype_effect, = second[1]
    if (source_effect.get("op") != "apply_source_characteristics_until_end_of_turn"
            or subtype_effect.get("op") != "modify_all_matching_permanents_until_end_of_turn"):
        return None
    amount = subtype_effect["power"]
    predicate = {**subtype_effect["predicate"], "types_all": [], "exclude_ref": "$source.zone_object"}
    return (
        (first[0], ({**source_effect, "power": amount, "toughness": amount},), first[2], first[3]),
        (second[0], ({**subtype_effect, "predicate": predicate},), second[2], second[3]),
    )


def _period_sentence_clauses(text: str) -> tuple[str, str] | None:
    from ..native_rules import native
    split_fixed_effect_sentences = native.split_fixed_effect_sentences

    return split_fixed_effect_sentences(text)


def _top_level_scope_text(text: str) -> str:
    """Exclude quoted and parenthetical rules from outer subject checks."""
    result=[];quoted=False;depth=0
    for character in text:
        if character == '"':quoted=not quoted;result.append(' ');continue
        if not quoted and character == '(':depth+=1;result.append(' ');continue
        if not quoted and character == ')' and depth:depth-=1;result.append(' ');continue
        result.append(' ' if quoted or depth else character)
    return ''.join(result)


def _two_sentence_clauses(text: str, *, source_name: str | None = None) -> tuple[str, str] | None:
    """Retain period grammar and close two top-level printed-order clauses."""
    if text.casefold().startswith("each opponent sacrifices a creature of their choice and "):
        from ..native_rules import native
        native_joined_sacrifice_return_clauses = native.native_joined_sacrifice_return_clauses

        if ordered := native_joined_sacrifice_return_clauses(" ".join(text.split())):
            return ordered
    existing = _period_sentence_clauses(text)
    if existing is not None:
        if tuple(part.casefold() for part in existing) == (
            "tap this creature.", "it gains indestructible until end of turn.",
        ):
            return existing[0], "This creature gains indestructible until end of turn."
        if (re.fullmatch(r"creatures you control (?:get|gain) [^.]+ until end of turn\.", existing[0], re.I)
                and existing[1].casefold() == "untap those creatures."):
            return existing[0], "Untap all creatures you control."
        team_followup = re.fullmatch(
            r"(?:those creatures|they) (?P<verb>get|gain) (?P<rest>[^.]+)\.",
            existing[1], re.I,
        )
        if (existing[0].casefold() == "untap all creatures you control."
                and team_followup is not None):
            return existing[0], f"Creatures you control {team_followup['verb'].lower()} {team_followup['rest']}."
        source = re.fullmatch(r'(?P<subject>.+?) (?:gets|gains) [^.]+\.', existing[0], re.I)
        action = re.fullmatch(r'(?P<action>Tap|Untap) it\.',existing[1],re.I)
        if source is not None and action is not None:
            subject = source["subject"]
            if re.fullmatch(r"this [A-Za-z]+", subject, re.I):
                return existing[0], f"{action['action']} {subject}."
            from ..rules.source_references import SourceReferenceSpec

            if source_name and SourceReferenceSpec(source_name).matches(subject):
                return existing[0], f"{action['action']} this permanent."
    if 'then' not in text.casefold() or (existing is not None and not re.match(r'Then\b',existing[1],re.I)):
        return existing
    normalized = text.strip()
    if not normalized.endswith('.'):
        return None
    clauses=[];start=0;depth=0;quoted=False;ordered=False;comma_then=False;skip_to=0
    for index,character in enumerate(normalized):
        if index < skip_to:continue
        if character == '"':quoted=not quoted;continue
        if quoted:continue
        if character == '(':depth+=1;continue
        if character == ')':
            if depth == 0:return None
            depth-=1;continue
        if depth:continue
        separator = re.match(r',\s+then\s+',normalized[index:],re.I) if character == ',' else None
        if separator is not None:
            clause=normalized[start:index].strip()
            if not clause:return None
            clauses.append(clause+'.');start=index+separator.end();skip_to=start;ordered=True;comma_then=True
        elif character == '.' and (index == len(normalized)-1 or normalized[index+1].isspace()):
            clause=normalized[start:index+1].strip()
            if clause == '.':return None
            clauses.append(clause);start=index+1
    if quoted or depth or normalized[start:].strip() or len(clauses) != 2:
        return None
    second=clauses[1]
    if re.match(r'Then\s+',second,re.I):
        second=re.sub(r'^Then\s+','',second,flags=re.I);ordered=True
    if not ordered or not second:
        return None
    first_scope=_top_level_scope_text(clauses[0]);second_scope=_top_level_scope_text(second)
    if second_scope.casefold().endswith(" with a counter on it."):
        from .counter_placement_templates import fixed_counter_placement_set_effect_template

        # The last pronoun qualifies each set member, independently of the first target.
        if fixed_counter_placement_set_effect_template(second) is not None:
            second_scope = second_scope[:-len(" on it.")]
    if re.search(r'\b(?:it|its|that|those|them|their|they|this way|if|unless|otherwise|when you do)\b',second_scope,re.I):
        return None
    if re.search(r'\bsearch(?:es)?\b',first_scope,re.I) or re.search(r'\bsearch(?:es)?\b',second_scope,re.I):
        return None
    if comma_then and re.search(r'\bmay\b',first_scope,re.I):
        return None
    if re.match(r'(?:draws|discards|mills|gains|loses|creates|sacrifices|exiles|shuffles|returns)\b',second,re.I):
        actor=re.match(r'(?P<actor>(?:Each|Target)\s+(?:player|opponent))\s+',first_scope,re.I)
        if actor is None:return None
        second=' '.join(actor['actor'].split())+' '+second
    return clauses[0],second


@dataclass(frozen=True, slots=True)
class FixedEffectClauseSequenceTemplate:
    """Exactly two independently closed effects sharing at most one target."""

    component_template_ids: tuple[str, str]
    _effects: tuple[Mapping[str, Any], Mapping[str, Any]]
    _target_schema: Mapping[str, Any] | None
    mechanic_ids: tuple[str, ...]
    shares_damage_target: bool = False

    def __post_init__(self) -> None:
        if (
            len(self.component_template_ids) != 2
            or any(not value for value in self.component_template_ids)
            or len(self._effects) != 2
            or len(self.mechanic_ids) < 2
            or self.mechanic_ids[0] != FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC
        ):
            raise ValueError("Fixed effect-clause sequence is malformed")
        object.__setattr__(self, "_effects", deepcopy(self._effects))
        object.__setattr__(self, "_target_schema", deepcopy(self._target_schema))

    @property
    def template_id(self) -> str:
        if self.shares_damage_target:
            return DAMAGE_ATTACK_REQUIREMENT_TEMPLATE
        first,second = self._effects
        if (self._target_schema is None and first.get("op") == "tap"
                and second.get("op") == "apply_source_characteristics_until_end_of_turn"
                and first.get("card") == second.get("card") == "$source.zone_object"):
            return TAP_SOURCE_CHARACTERISTIC_TEMPLATE
        if (self._target_schema is None and first.get('op')=='apply_source_characteristics_until_end_of_turn'
                and first.get('card')=='$source.zone_object' and second.get('card')=='$source.zone_object'
                and second.get('op') in {'tap','untap'}):
            return SOURCE_CHARACTERISTIC_TAP_TEMPLATE
        return "fixed-effect-clause-sequence-v1"

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        return deepcopy(self._effects)

    @property
    def target_schema(self) -> Mapping[str, Any] | None:
        return deepcopy(self._target_schema)

    def compiled(self) -> CompiledEffectTemplate:
        return (
            self.template_id,
            self.effects,
            self.target_schema,
            self.mechanic_ids,
        )


def _optional_controlled_token_copy_clauses(text, compile_clause):
    normalized = " ".join(text.split())
    tail = (" Then you may choose a token you control. If you do, each other token you control "
            "becomes a copy of that token.")
    if not normalized.casefold().endswith(tail.casefold()):
        return None
    first = compile_clause(normalized[:-len(tail)])
    if (first[0] is None or len(first[1]) != 1 or first[2] is not None
            or first[1][0].get("op") != "create_token"
            or type(first[1][0].get("quantity")) is not int or first[1][0]["quantity"] != 1):
        return None
    from ..token_copy_recipes import optional_controlled_token_copy_effect

    return first, ("optional-controlled-token-copy-v1", (optional_controlled_token_copy_effect(),),
                   None, ("cr-111-tokens",))


def fixed_proliferate_sequence_template(
    text: str,
    *,
    allow_repeated_clause: bool = False,
) -> CompiledEffectTemplate | None:
    """Lower the complete fixed result to two ordinary Proliferate instructions."""
    from .oracle_source_text import without_parenthetical_reminder

    normalized = " ".join(without_parenthetical_reminder(text).split())
    pattern = (
        r"proliferate(?: twice\.?|, then proliferate again\.?)"
        if allow_repeated_clause
        else r"proliferate twice\.?"
    )
    if not re.fullmatch(
        pattern,
        normalized,
        re.IGNORECASE,
    ):
        return None
    from .proliferate_templates import ProliferateEffectTemplate

    leaf = ProliferateEffectTemplate()
    return (
        FIXED_PROLIFERATE_SEQUENCE_TEMPLATE,
        (dict(leaf.effects[0]), dict(leaf.effects[0])),
        leaf.target_schema,
        (FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC, *leaf.mechanics),
    )


def fixed_effect_clause_sequence_template(
    text: str,
    *,
    compile_clause: ClauseCompiler,
    compile_amount_clause: ClauseCompiler | None = None,
    source_name: str | None = None,
    damage_life: tuple[str, str] | None = None,
) -> FixedEffectClauseSequenceTemplate | None:
    """Lower two complete clauses already owned independently, in order."""

    from ..rules.attacker_cadet import matches_cadet_haste_effects
    from .fixed_damage_life_sequences import fixed_damage_life_clauses

    normalized = " ".join(text.strip().split())
    shared = _DAMAGE_ATTACK_REQUIREMENT.fullmatch(normalized)
    paired_block = re.fullmatch(
        r"(Target creature (?:gets \+[1-9]\d*/\+[1-9]\d*|gains deathtouch) until end of turn)"
        r" and must be blocked this turn if able\.", normalized, re.I,
    )
    compiled = (_fixed_upkeep_payment_clauses(text, compile_clause)
                or _optional_controlled_token_copy_clauses(text, compile_clause)
                or _source_counter_and_self_prevention_clauses(text, compile_clause, source_name)
                or _source_counter_and_source_action_clauses(text, compile_clause, source_name)
                or _source_and_subtype_hand_pump_clauses(text, compile_amount_clause or compile_clause, source_name))
    if paired_block:
        compiled = (compile_clause(paired_block[1] + "."), compile_clause("Target creature must be blocked this turn if able."))
    if damage_life is None:
        damage_life = fixed_damage_life_clauses(text)
    if compiled is None:
        seq_sac = _SEQUENTIAL_SACRIFICE.fullmatch(normalized)
        shared_eot = _SHARED_UNTIL_END_OF_TURN.fullmatch(normalized)
        clauses = (
            (shared["damage"], "Target creature attacks this turn if able.") if shared
            else (f"{seq_sac['subject']} {seq_sac['first']}.", f"{seq_sac['subject']} {seq_sac['second']}.") if seq_sac
            else (f"{shared_eot['first']} until end of turn.", f"{shared_eot['second']} until end of turn.") if shared_eot
            else (damage_life or _two_sentence_clauses(text, source_name=source_name))
        )
        if clauses is None:
            return None
        compiled = tuple(compile_clause(clause) for clause in clauses)
        if shared_eot is not None and any(
            len(effects) != 1 or not str(effects[0].get("op") or "").endswith("_until_end_of_turn")
            for _tid, effects, _ts, _mechs in compiled
        ):
            return None
    from .attraction_templates import ATTRACTION_OPERATION
    if any(
        template_id is None
        or len(effects) != 1
        or effects[0].get("op") == ATTRACTION_OPERATION
        or not mechanics
        or FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC in mechanics
        for template_id, effects, _target_schema, mechanics in compiled
    ):
        return None
    # The closed program owns fractional amounts alongside independent draws.
    # Leave both original sentences for its separate component validation.
    from ..fractional_quantity_model import HALF_LIFE_MECHANIC
    if (compiled[0][0] == "draw-controller-v1"
            and HALF_LIFE_MECHANIC in compiled[1][3]
            and compiled[1][1][0].get("player") == "$controller"):
        return None
    if matches_cadet_haste_effects(tuple(effects[0] for _, effects, _, _ in compiled)):
        return None
    if (damage_life is not None
            and compiled[0][1][0].get('op') not in {'damage', 'damage_fixed_set', 'damage_each_opponent'}):
        # A conjoined life result inside a payment, optional result or condition
        # belongs to that instruction, rather than the surrounding trigger.
        return None
    targeted = tuple(
        target_schema
        for _template_id, _effects, target_schema, _mechanics in compiled
        if target_schema is not None
    )
    if shared is not None or paired_block is not None:
        if len(targeted) != 2 or targeted[0] != targeted[1]:
            return None
    elif len(targeted) > 1:
        return None
    return FixedEffectClauseSequenceTemplate(
        component_template_ids=tuple(
            str(template_id)
            for template_id, _effects, _target_schema, _mechanics in compiled
        ),
        _effects=tuple(
            deepcopy(effects[0])
            for _template_id, effects, _target_schema, _mechanics in compiled
        ),
        _target_schema=targeted[0] if targeted else None,
        shares_damage_target=shared is not None,
        mechanic_ids=tuple(
            dict.fromkeys(
                (
                    FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC,
                    *(
                        mechanic
                        for _template_id, _effects, _target_schema, mechanics
                        in compiled
                        for mechanic in mechanics
                    ),
                )
            )
        ),
    )


__all__ = [
    "FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC",
    "FixedEffectClauseSequenceTemplate",
    "fixed_effect_clause_sequence_template",
]
