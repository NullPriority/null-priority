"""Present a payable combination of already-delegated objects on a private cast form."""
from __future__ import annotations

from collections.abc import Mapping

from .errors import GameRuleError
from .rules.casting.face_queries import cast_offer_id
from .rules.casting.proposal import _spell_semantic_key


_PAYMENT_FIELDS = frozenset({"improvise_cards", "convoke_cards", "delve_cards", "waterbend_cards"})


def _present_price(variant, issued, price):
    """Use the complete allocation from one quote, never portions of different quotes."""
    if any(issued.get(k) != price.get(k) for k in (
        "id", "kind", "requirements", "snow", "permission_source", "choice_schema",
    )):
        return
    schema = issued.get("choice_schema") or {}
    payments = price.get("recommended_payment_refs")
    if not isinstance(payments, Mapping) or set(payments) != _PAYMENT_FIELDS.intersection(schema):
        return
    attached = []
    used = set()
    for name, refs in payments.items():
        fields = [f for f in variant["fields"] if f.get("name") == name]
        if len(fields) != 1 or fields[0].get("control") != "refs":
            return
        field, spec = fields[0], schema[name]
        low, high = field.get("minimum"), field.get("maximum")
        offered = [option.get("value") for option in field.get("options", ())]
        if (
            not isinstance(spec, Mapping) or spec.get("type") != "object_ref_array"
            or type(low) is not int or type(high) is not int
            or low != spec.get("minimum") or high != spec.get("maximum")
            or offered != spec.get("legal_refs") or not isinstance(refs, list)
            or not 0 <= low <= len(refs) <= high
            or not all(isinstance(ref, str) and ref for ref in (*offered, *refs))
            or len(set(offered)) != len(offered) or len(set(refs)) != len(refs)
            or not set(refs).issubset(offered) or used.intersection(refs)
        ):
            return
        used.update(refs)
        attached.append((field, list(refs)))
    for field, refs in attached:
        field["payment_refs"] = refs
    return True


def _present_variable_payment(host, seat, card, program, variant, issued):
    """Bind X and all contributions to the same payable price.

    The ordinary hint is quoted at zero. Its X maximum may require a
    different set of creatures. Never exceed the original selector caps.
    """
    x = next((f for f in variant["fields"] if f.get("name") == "x" and f.get("control") == "integer"), None)
    if x is None or x.get("minimum") != 0 or type(x.get("maximum")) is not int:
        return
    schema = issued.get("choice_schema") or {}
    payment_names = _PAYMENT_FIELDS.intersection(schema)
    if not payment_names or set(schema) != payment_names | {"x"}:
        return
    x["payment_x"] = 0
    amount = x["maximum"]
    # Bound re-quotes: the maximum, then the amount left after excluding
    # payments in excess of the issued selector's capacity.
    for _ in range(2):
        if amount <= 0:
            break
        try:
            options = host._cast_cost_options(seat, card, program, hint=True, response={"x": amount})
        except (GameRuleError, KeyError, ValueError):
            return
        prices = [p for p in options if all(p.get(k) == issued.get(k) for k in (
            "id", "kind", "permission_source", "snow",
        ))]
        if len(prices) != 1:
            return
        price = prices[0]
        quoted = price.get("choice_schema") or {}
        payments = price.get("recommended_payment_refs") or {}
        if set(quoted) != set(schema) or quoted.get("x") != schema["x"] or set(payments) != payment_names:
            return
        excess = 0
        for name in payment_names:
            old, new = schema[name], quoted[name]
            if ({**new, "maximum": old["maximum"]} != old
                    or not isinstance(payments[name], list)
                    or len(payments[name]) > new.get("maximum", -1)):
                return
            excess += max(0, len(payments[name]) - old["maximum"])
        if not excess:
            # Apply only matching references validated against the original
            # grant. The new remaining mana amount is specific to this X.
            if _present_price(variant, {**issued, "requirements": price["requirements"]},
                              {**price, "choice_schema": schema}):
                x["payment_x"] = amount
            return
        amount -= excess


def present_cast_payments(host, seat, offers):
    """Annotate detached ordinary hand offers. The command still validates the payment."""
    from .turn_priority_owner import inspection_telemetry_scope

    # Repricing can enumerate targets, including for each proposed value of X.
    # Reading a packet must not advance the counters in a replay checkpoint.
    with inspection_telemetry_scope(host.state):
        _annotate_cast_payments(host, seat, offers)


def _annotate_cast_payments(host, seat, offers):
    for offer in offers:
        if (
            offer.get("action") != "cast" or offer.get("from") != "hand" or offer.get("seat") != seat
            or offer.get("expiry_revision") != host.state.revision
            or offer.get("face") or offer.get("cast_method") or not offer.get("cost_options")
        ):
            continue
        variants = (offer.get("form") or {}).get("variants") or {}
        if variants.get("field") != "cost_option":
            continue
        requested = [
            option for option in variants["options"]
            if any(f.get("name") in _PAYMENT_FIELDS for f in option["fields"])
        ]
        if not requested:
            continue
        hand = (host.state.cards[oid] for oid in host.state.players[seat].zones["hand"])
        card = next((c for c in hand if c.ref == offer.get("card")), None)
        if card is None or card.owner != seat or card.zone != "hand" or card.face_down:
            continue
        try:
            record = host.card_record(card)
            if not record or record.faces or offer.get("id") != cast_offer_id(card, record, None):
                continue
            program = host.semantics.get(_spell_semantic_key(record, None))
            prices = host._cast_cost_options(seat, card, program, hint=True)
        except (GameRuleError, KeyError, ValueError):
            continue
        for variant in requested:
            key = variant["value"]
            issued = [row for row in offer["cost_options"] if row.get("id") == key]
            current = [row for row in prices if row.get("id") == key]
            if len(issued) == len(current) == 1:
                if _present_price(variant, issued[0], current[0]):
                    _present_variable_payment(host, seat, card, program, variant, issued[0])
