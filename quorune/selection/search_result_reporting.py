"""Publish committed search counts and the choosing seat’s private result."""

from dataclasses import replace
from typing import Sequence

from ..library_search_model import project_semantic_search_result_publication
from ..model import CardInstance
from ..rules.targeted_library_exile import is_targeted_library_creature_entry


def log_semantic_search_result(
    host,
    seat,
    item,
    effect,
    *,
    destination_spec: str,
    destination: str,
    moved: Sequence[CardInstance],
) -> None:
    reveal = bool(effect.get("reveal", False))
    from ..search_allocation import allocated_search_result_details
    allocation_details = allocated_search_result_details(effect, moved)
    publication = project_semantic_search_result_publication(
        effect,
        source=item.ref,
        destination_spec=destination_spec,
        destination=destination,
        reveal=reveal,
        moved=moved,
        allocation_details=allocation_details,
    )
    if is_targeted_library_creature_entry(effect):
        public_refs = frozenset(publication.public_details["objects"])
        public_objects = tuple(card for card in publication.public_changed_objects if card.ref in public_refs)
        publication = replace(
            publication, public_count=len(public_objects), public_changed_objects=public_objects,
            public_details={**publication.public_details, "count": len(public_objects)},
        )
    host._log(
        seat,
        "library.search",
        f"{seat} searched {effect.get('zone', 'library')} and found "
        f"{publication.public_count} card(s).",
        publication.public_details,
        importance=2,
        changed_objects=[card.object_id for card in publication.public_changed_objects],
        changed_players=[seat],
    )
    host._log(
        seat,
        "library.search.private",
        f"{seat} selected {len(moved)} private search object(s).",
        publication.private_details,
        visibility=[seat, "analyst"],
        importance=0,
        changed_objects=[card.object_id for card in moved],
        changed_players=[seat],
    )
