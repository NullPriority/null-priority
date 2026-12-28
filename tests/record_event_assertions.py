"""Assertions for standard Game Record event history and viewer activity."""

from copy import copy
import json

from quorune.projection import StateProjector
from quorune.record import event_for_trace, event_from_record


def assert_standard_event_pages(case, live, loaded, pages):
    """Compare the complete persisted journal before projecting its newest page."""
    case.assertEqual("standard", live.state.config.trace_level)
    case.assertEqual("standard", loaded.state.config.trace_level)
    case.assertEqual(live.state.event_sequence, loaded.state.event_sequence)
    # Standard omits bookkeeping and some summaries. Build the expected
    # journal from the live events only, including the JSON wire conversion.
    expected = copy(live.state)
    expected.events = [
        event_from_record(json.loads(json.dumps(row, allow_nan=False)))
        for event in live.state.events
        if (row := event_for_trace(event, "standard")) is not None
    ]
    case.assertEqual(len(expected.events), len(loaded.state.events))
    for original, saved in zip(expected.events, loaded.state.events, strict=True):
        case.assertTrue(original.to_dict() == saved.to_dict(), f"record event {original.event_id}")
    projector = StateProjector(live.engine.card_db, expected)
    case.assertEqual({"pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"}, set(pages))
    for viewer, page in pages.items():
        case.assertTrue(projector.event_page(viewer, newest=True) == page, f"record page {viewer}")
