"""Exact battlefield receiver queries qualified by the ability they grant."""

from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec, object_query_capabilities
from ..creature_subtypes import canonical_creature_subtype
from . import regex_working_set as re


def ability_qualified_query_subject(subject, abilities):
    subject = subject.casefold()
    abilities = abilities.casefold()
    # CR 611.3a, 613.1f. Reevaluate the qualifying permanents in layer 6.
    exclude_source = False
    if (subject.removeprefix("other ") == "creatures you control with counters on them"
            and abilities in {"lifelink", "trample", "hexproof", "flying and haste"}):
        exclude_source = subject.startswith("other ")
        predicate = ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",),
            state_predicate=PermanentStatePredicateSpec(minimum_total_counter_count=1),
        )
    elif abilities == "flying" and (match := re.fullmatch(
            r"each other ([a-z'-]+) you control with a \+1/\+1 counter on it", subject)):
        subtype = canonical_creature_subtype(match[1])
        if subtype is None:
            return None
        predicate = ObjectQuerySpec(
            zones=("battlefield",), subtypes_all=(subtype,),
            state_predicate=PermanentStatePredicateSpec(counter_name="+1/+1", minimum_counter_count=1),
        )
        exclude_source = True
    elif subject == "other legendary permanents you control" and abilities == "indestructible":
        predicate = ObjectQuerySpec(zones=("battlefield",), supertypes_all=("legendary",))
        exclude_source = True
    elif subject == "armies you control" and abilities == "trample":
        predicate = ObjectQuerySpec(zones=("battlefield",), subtypes_all=("army",))
    else:
        predicate = None
    if predicate is not None:
        return (
            ("source_controller", predicate, exclude_source),
            object_query_capabilities(predicate),
            "continuous-fixed-query-keyword-grant-v2",
        )
    if subject == "permanents you control with counters on them" and abilities == "ward {1}":
        predicate = ObjectQuerySpec(
            zones=("battlefield",),
            state_predicate=PermanentStatePredicateSpec(minimum_total_counter_count=1),
        )
        return (
            ("source_controller", predicate, False),
            object_query_capabilities(predicate),
            "continuous-controlled-countered-permanent-ward-v1",
        )
    if subject == "creatures you control with toxic" and abilities == "lifelink":
        predicate = ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",), keywords_all=("toxic",),
        )
        return (
            ("source_controller", predicate, False),
            ("damage.result.toxic",),
            "continuous-fixed-query-keyword-grant-v2",
        )
    return None
