"""Project card visibility in one zone without exposing private pile references."""

from .rules.exile_piles import EXILE_PILE_TAG_ANNOTATION


def project_zone(view, object_ids, principal, *, public_unordered, public_hand):
    rows = []
    masked = 0
    for oid in object_ids:
        card = view.state.cards[oid]
        if (card.zone == "exile" and card.face_down and EXILE_PILE_TAG_ANNOTATION in card.annotations
                and not view._card_visible(card, principal)):
            masked += 1
            rows.append({"id": f"hidden-exile-{card.owner}-{masked}", "n": "?", "fd": 1})
        else:
            rows.append(view._obj(card, principal, public_hand=public_hand))
    if public_unordered and principal not in {"analyst", "admin"}:
        rows.sort(key=lambda row: row.get("id", ""))
    return rows
