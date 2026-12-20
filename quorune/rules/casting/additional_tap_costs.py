from __future__ import annotations

"""Identity-pinned fixed tap reservations composing existing mana/payment owners."""

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import asdict, dataclass
import re
from ...object_predicate import ObjectQuerySpec
from ...object_query import object_query_result,query_objects
from ..activation_costs import FixedTapCostCandidate
from ..tap_additional_cost import COLOR_TAP_SCHEMA_VERSION, fixed_tap_additional_cost, FixedTapAdditionalCost
from ..fixed_payment_groups import fixed_color_tap_zone_costs


def _tap_cost(option):
    costs=option.get('additional_costs',())
    found=[cost for raw in costs if (cost:=fixed_tap_additional_cost(raw)) is not None]
    if found and (len(found)!=1 or (len(costs)!=1 and not fixed_color_tap_zone_costs(costs))):
        raise ValueError('Fixed tap casting price requires a closed payment group')
    return found[0] if found else None


def _candidates(host,seat,cost,source_object_id):
    if cost.schema_version == COLOR_TAP_SCHEMA_VERSION:
        from .source_placement import prospective_sacrifice_read_host
        host = prospective_sacrifice_read_host(host, seat, source_object_id)
    rows=[]
    for oid in host.state.players[seat].zones['battlefield']:
        card=host.state.cards[oid];data=host._effective_card_data(card)
        rows.append(object_query_result(card,data,type_parts=host._type_parts(str(data.get('type_line') or '')),
            known_to_actor=True,attached_to_ref=None))
    predicate=ObjectQuerySpec(zones=('battlefield',),controller=seat,types_any=cost.permanent_types,
        subtypes_all=cost.creature_subtypes,colors_all=cost.colors_all,keywords_all=cost.keywords_all,tapped=False,known_to_actor=True)
    return tuple(host.state.cards[row.object_id] for row in sorted(query_objects(rows,predicate),key=lambda r:r.ref))


def _option_candidates(host, seat, cost, source, option):
    from ...harmonize import TAP_PAYMENT, HarmonizeTapPayment

    candidates = _candidates(host, seat, cost, source.object_id)
    if TAP_PAYMENT not in option:
        return candidates
    payment = HarmonizeTapPayment.from_dict(option[TAP_PAYMENT])
    return tuple(card for card in candidates if payment.matches(card))


def _fact(cost,cards):
    return {'schema_version':1,'cost':cost.to_descriptor(),'objects':[asdict(FixedTapCostCandidate(c.object_id,c.ref,c.logical_object_id)) for c in cards]}


_DISCRIMINATOR_KEYS = (
    "kind", "type", "field", "purpose", "cast_method", "mechanic", "id",
    "cost_option", "payment", "condition", "requires", "count_parameter",
    "alternative_cost", "additional_cost", "cast_condition",
    "mechanic_id", "ability_id", "handler_id", "cost_id",
    "capability_id", "choice_field", "base_cost_option",
    "op", "template_id", "ability", "method", "cost_kind",
    "payment_kind", "payment_method", "source_kind", "keyword",
    "mode", "predicate", "parameter", "param", "rule", "rule_id",
)
_NAMESPACE_SPLIT = re.compile(r"[./]")
_CAMEL_BOUNDARY = re.compile(r"([a-z0-9])([A-Z])")


def reject_unbound_cast_declarations(option):
    # Fixed reservations (including convoke) cannot establish a declaration.
    # Only a closed, schema-1, fingerprint-verified Beam me up option is admitted;
    # all other imitation/unbound receipts are strictly rejected.
    from ...beam_me_up import is_admitted_beam_me_up_option

    pending = [option]
    seen = set()
    while pending:
        row = pending.pop()
        if id(row) in seen:
            continue
        if isinstance(row, Mapping):
            seen.add(id(row))
            if is_admitted_beam_me_up_option(row):
                continue
            # Scalar discriminator values carry the same authority as keys.
            # Never inspect free text, labels or arbitrary target values.
            for name in (*row.keys(), *(row.get(k) for k in _DISCRIMINATOR_KEYS)):
                if not isinstance(name, str):
                    continue
                # Composite option IDs encode additions after '+' and instance
                # IDs after ':'. Inspect each '::', '.', or '/' namespace segment
                # while keeping single-colon instance refs opaque.
                for component in name.split("+"):
                    for namespace in component.split("::"):
                        for part in _NAMESPACE_SPLIT.split(namespace.partition(":")[0]):
                            _reject_unbound_mechanic(part)
            pending.extend(row.values())
        elif isinstance(row, (list, tuple, set, frozenset)):
            seen.add(id(row))
            pending.extend(row)


def _reject_unbound_mechanic(part):
    normalized = _CAMEL_BOUNDARY.sub(r"\1_\2", part)
    token = "_".join(normalized.casefold().replace("-", " ").split())
    for keyword in ("teamwork", "using_teamwork", "used_teamwork",
                    "beam_me_up", "sticker_kicker"):
        if token == keyword or token.startswith(keyword + "_"):
            if keyword == "beam_me_up":
                raise ValueError("Beam me up requires an admitted alternative price")
            if keyword == "sticker_kicker":
                raise ValueError("Sticker kicker requires a conditional ticket cost")
            raise ValueError("Teamwork requires a linked additional cost")


# Proposal imports the historical name.
reject_unbound_teamwork = reject_unbound_cast_declarations


def validate_fixed_tap_payment(host,seat,source,option):
    reject_unbound_cast_declarations(option)
    cost=_tap_cost(option);raw=option.get('fixed_additional_tap_payment')
    if cost is None:
        if raw is not None:raise ValueError('Fixed tap payment has no current casting price')
        return ()
    if (not isinstance(raw,Mapping) or set(raw)!={'schema_version','cost','objects'}
            or type(raw['schema_version']) is not int or raw['schema_version']!=1
            or FixedTapAdditionalCost.from_descriptor(raw['cost'])!=cost or type(raw['objects']) is not list
            or len(raw['objects'])!=cost.count):raise ValueError('Fixed tap payment snapshot is malformed')
    identities=[]
    for row in raw['objects']:
        if not isinstance(row,Mapping) or set(row)!={'object_id','object_ref','logical_object_id'}:raise ValueError('Fixed tap object identity is malformed')
        identities.append(FixedTapCostCandidate(**row))
    return _resolve_tap_identities(source, identities, _option_candidates(host, seat, cost, source, option))


def _resolve_tap_identities(source, identities, candidates):
    """Require distinct live incarnations in declaration order for any tap cost."""
    for field in ("object_id", "object_ref", "logical_object_id"):
        if len({getattr(row, field) for row in identities}) != len(identities):
            raise ValueError("Fixed tap payment repeats an object")
    current = {card.object_id: card for card in candidates}
    result = []
    for identity in identities:
        card = current.get(identity.object_id)
        if (card is None or card.object_id == source.object_id or card.ref != identity.object_ref
                or card.logical_object_id != identity.logical_object_id):
            raise ValueError("Fixed tap cost source changed since its proposal")
        result.append(card)
    return tuple(result)


@dataclass(frozen=True, slots=True)
class TeamworkDeclaration:
    """Immutable announcement. Only payment, never later effects, checks live power."""
    threshold: int
    declared: bool
    identities: tuple[FixedTapCostCandidate, ...]

    def __post_init__(self):
        if (type(self.threshold) is not int or self.threshold < 0 or type(self.declared) is not bool
                or type(self.identities) is not tuple
                or any(not isinstance(row, FixedTapCostCandidate) for row in self.identities)
                or (not self.declared and self.identities)):
            raise ValueError("Invalid teamwork declaration")

    def conditional_targets(self, targets, *, required):
        if not isinstance(targets, (list, tuple)) or type(required) is not int or required < 0 or len(targets) != (required if self.declared else 0):
            raise ValueError("Teamwork targets disagree with the declaration")
        return tuple(targets)

    def payment(self, host, seat, source):
        if not self.declared:
            return ()
        from .source_placement import prospective_sacrifice_read_host

        view = prospective_sacrifice_read_host(host, seat, source.object_id)
        # Only the predicate is shared with fixed tap. Teamwork has no fixed count.
        candidates = _candidates(view, seat, FixedTapAdditionalCost(1, ("creature",)), source.object_id)
        selected = _resolve_tap_identities(source, self.identities, candidates)
        if sum(view._numeric_stat(card.object_id, "power") for card in selected) < self.threshold:
            raise ValueError("Insufficient total power for teamwork")
        return selected


def _partial_payment_possible(host,seat,option,mechanics,response,*,spend_context,selected):
    from ...printed_mana_cost_model import cast_snow_payment_kwargs
    from .costs import _apply_payment_mechanics
    candidate=deepcopy(option)
    payment=_apply_payment_mechanics(host,seat,candidate,mechanics,response,hint=True,spend_context=spend_context,reserved_cards=selected)
    if payment is None:return False
    # The ordinary owners jointly account for Convoke, Improvise, Delve and mana.
    return host._cost_is_affordable(seat,candidate['requirements'],exclude_sources={c.object_id for c in payment[1]},
        spend_context=spend_context,**cast_snow_payment_kwargs(candidate))


def _payable_selections(host,seat,option,cost,candidates,mechanics,response,spend_context):
    """Exact search, pruning when even fewer reservations cannot leave a payment."""
    def search(start,selected):
        if len(candidates)-start<cost.count-len(selected):return
        if not _partial_payment_possible(host,seat,option,mechanics,response,spend_context=spend_context,selected=selected):return
        if len(selected)==cost.count:
            yield tuple(selected)
            return
        for index in range(start,len(candidates)):
            yield from search(index+1,(*selected,candidates[index]))
    yield from search(0,())


def _merge_color_tap_hints(options, group):
    from ..action_proposals import CastCostOption
    rows = [option.to_dict() for option in options]
    fields = ("tap_cost_cards", group[1].choice_field) if group else ("tap_cost_cards",)
    first = rows[0]
    for field in fields:
        first["choice_schema"][field]["legal_refs"] = list(dict.fromkeys(
            ref for row in rows for ref in row["choice_schema"][field]["legal_refs"]
        ))
    return CastCostOption.from_dict(first)


def finalize_fixed_tap_option(host,seat,source,option,program,mandatory,mechanics,response,*,hint,spend_context,has_x,cast_type_line):
    from .costs import _finalize_option_payment
    probe={**option,'additional_costs':list(mandatory)}
    try:cost=_tap_cost(probe)
    except ValueError:return None
    common=dict(hint=hint,spend_context=spend_context,has_x=has_x,cast_type_line=cast_type_line)
    if cost is None:return _finalize_option_payment(host,seat,source,option,program,mandatory,mechanics,response,**common)
    candidates=_option_candidates(host,seat,cost,source,option)
    if len(candidates)<cost.count:return None
    refs=[c.ref for c in candidates]
    choice={'tap_cost_cards':{'type':'object_ref_array','legal_refs':refs,'minimum':cost.count,'maximum':cost.count,
        'distinct':True,'zone':'battlefield','payment':'tap','label':'Tap matching untapped permanents'}}
    if hint:
        selections=_payable_selections(host,seat,option,cost,candidates,mechanics,response,spend_context)
    else:
        values=response.get('tap_cost_cards');byref={c.ref:c for c in candidates}
        if (type(values) is not list or len(values)!=cost.count or any(type(v) is not str for v in values)
                or len(set(values))!=len(values) or any(v not in byref for v in values)):return None
        selections=(tuple(byref[v] for v in values),)
    exact_hints = hint and cost.schema_version == COLOR_TAP_SCHEMA_VERSION
    results = []
    for selected in selections:
        candidate=deepcopy(option);candidate['additional_costs']=list(mandatory)
        candidate['fixed_additional_tap_payment']=_fact(cost,selected)
        if hint:candidate.setdefault('recommended_payment_refs',{})['tap_cost_cards']=[c.ref for c in selected]
        tap_choices = {"tap_cost_cards": {**choice["tap_cost_cards"],
            "legal_refs": [card.ref for card in selected]}} if exact_hints else choice
        result=_finalize_option_payment(host,seat,source,candidate,program,mandatory,mechanics,response,
            reserved_cards=selected,tap_choice_schema=tap_choices,**common)
        if result is not None:
            if not exact_hints:
                return result
            results.append(result)
    return _merge_color_tap_hints(results, fixed_color_tap_zone_costs(mandatory)) if results else None
