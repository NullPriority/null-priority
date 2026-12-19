"""A selective zone permission should observe the announced characteristics."""

from unittest.mock import patch

from quorune.record import authoritative_state_hash
from quorune.rules.casting.face_queries import candidate_zone_cast_permission
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import _resolve_cast_source


def assert_exclusive_permission(case, engine, source, alternatives):
    """Match each expected view exactly once and deny every other selection."""
    before = authoritative_state_hash(engine.state)
    for permitted, expected in alternatives:
        with case.subTest(permitted=permitted):
            def only_selected(seat, card):
                values = engine._effective_card_data(card)
                observed = tuple(values.get(field) for field in ("name", "mana_cost", "power", "toughness"))
                return seat == "A" and card.ref == source.ref and observed == expected

            with patch.object(engine, "_compiled_zone_cast_permission", side_effect=only_selected):
                case.assertTrue(candidate_zone_cast_permission(engine, "A", source))
                for selected, _ in alternatives:
                    request = CastProposalRequest.from_submission(
                        "A", {"card": source.ref, "from": "exile", "pay": "auto", **selected},
                    )
                    if selected == permitted:
                        case.assertEqual(source.object_id, _resolve_cast_source(engine, request).object_id)
                    else:
                        with case.assertRaises(CastProposalError) as denied:
                            _resolve_cast_source(engine, request)
                        case.assertEqual("zone_permission", denied.exception.reason)
                    case.assertEqual(before, authoritative_state_hash(engine.state))
    with patch.object(engine, "_compiled_zone_cast_permission", return_value=False):
        case.assertFalse(candidate_zone_cast_permission(engine, "A", source))
    case.assertEqual(before, authoritative_state_hash(engine.state))
