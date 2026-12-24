"""Shared canonical option-pair construction for resolving cast offers."""

from ..discover_model import discover_options_fingerprint


def fingerprinted_cast_option_pairs(
    host,
    actor,
    card,
    *,
    origin,
    id_prefix,
    resolving_payment="free",
    method_filter=None,
    offer_filter=None,
    fingerprint_key="logical_object_id",
    include_card_ref_in_id=False,
    label_from_offer=True,
    default_price_label="Cast without paying its mana cost",
):
    """Build ``(public, canonical, card)`` tuples from canonical cast offers."""
    from .casting.face_queries import offered_cast_methods
    from .casting.proposal import build_cast_offer

    pairs = []
    for method, face in offered_cast_methods(host, card):
        if method_filter is not None and not method_filter(method, face):
            continue
        result = build_cast_offer(
            host, actor, card, cast_method=method, face_name=face,
            resolving_payment=resolving_payment, resolving_origin=origin,
        )
        if result.offer is None:
            continue
        if offer_filter is not None and not offer_filter(method, face):
            continue
        offer = result.offer.to_dict(include_fingerprint=False)
        title = offer["label"] if label_from_offer else card.printed_name
        fallback = default_price_label if label_from_offer else offer["label"]
        for price in offer["cost_options"]:
            canonical = {**price, "face": offer.get("face"), "cast_method": method}
            fingerprint = discover_options_fingerprint(({
                fingerprint_key: card.logical_object_id,
                "price": canonical,
            },))
            option_id = (
                f"{id_prefix}:{card.ref}:{fingerprint}"
                if include_card_ref_in_id
                else f"{id_prefix}:{fingerprint}"
            )
            public = {
                **canonical,
                "id": option_id,
                "card": card.ref,
                "label": f"{title} — {price.get('label', fallback)}",
            }
            pairs.append((public, canonical, card))
    return tuple(pairs)
