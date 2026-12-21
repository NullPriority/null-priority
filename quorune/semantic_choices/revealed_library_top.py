"""Capture each public library top before resolving the shared reveal in APNAP order."""

from ..carddb_characteristics import library_reveal_printed_identity
from ..rules.committed_quantity_followups import CommittedQuantityFollowup
from ..rules.revealed_library_top import RevealedMaximumDamage
from ..semantic_runtime import RevealLibraryCardsIntent
from ..semantic_runtime.intents import RevealEachLibraryTopIntent


def reveal_each_library_top(host, intent: RevealEachLibraryTopIntent) -> CommittedQuantityFollowup:
    host._require_seat(intent.actor, in_game=True)

    maximum = 0
    reveals = []
    land_count = 0
    for seat in host.apnap_order():
        library = host.state.players[seat].zones["library"]
        if not library:
            continue
        card = host.state.cards[library[-1]]
        record = host.card_db.by_oracle_id(card.oracle_id)
        name, type_line = library_reveal_printed_identity(record)
        if isinstance(intent.followup, RevealedMaximumDamage):
            value = host._effective_card_data(card)["mana_value"]
            if type(value) not in (int, float) or value < 0 or value % 1:
                raise ValueError("Invalid revealed card mana value")
            maximum = max(maximum, int(value))
        land_count += "land" in host._type_parts(type_line)[0]
        reveals.append((seat, card.ref, name))

    for seat, ref, name in reveals:
        host.reveal_library_cards_intent(
            RevealLibraryCardsIntent(intent.actor, seat, seat, (ref,), intent.reason, public=True),
            public_top_name=name,
        )
    if isinstance(intent.followup, RevealedMaximumDamage):
        return intent.followup.committed(maximum)
    return intent.followup.from_revealed_counts(lands=land_count, nonlands=len(reveals) - land_count)
