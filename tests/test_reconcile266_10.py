from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.paired_kicker import paired_kicker_spec
from quorune.rules.action_proposals import freeze_json
from quorune.rules.casting.commit import _revalidate_cast_announcement
from quorune.rules.casting.model import CastProposalError
from quorune.rules.casting.proposal import (
    PRINTED_MANA_COST_VERSION_FIELD, STRICT_ANNOUNCED_CAST_X_VERSION, _submitted_choices,
)


class PairedDeclaration(TestCase):
    def test_resolved_choice_precedes_source_and_payment(self):
        first, second, _ = paired_kicker_spec("Kicker {R} and/or {U}").cast_cost_options()
        first = {**first, "id": "other+" + first["id"]}
        second = {**second, "id": "other+" + second["id"]}
        normal = {"kind": "normal", "id": "normal"}
        for strict in (False, True):
            state = SimpleNamespace()
            version = STRICT_ANNOUNCED_CAST_X_VERSION
            if strict:
                setattr(state, PRINTED_MANA_COST_VERSION_FIELD, version)
            host = SimpleNamespace(state=state)
            for announced, selected in ((first, second), (first, normal), (normal, first), (first, first)):
                response = {"cost_option": announced["id"]}
                details = {"selected_cost_option": selected,
                           "submitted_cast_choices": _submitted_choices(response)}
                if strict:
                    details["cast_declaration"] = dict(response, version=version, x=None)
                proposal = SimpleNamespace(details=freeze_json(details), cost_option_id=announced["id"])
                with self.subTest(strict=strict, choice=announced["id"], actual=selected["id"]), patch(
                    "quorune.rules.casting.source_placement.revalidate_cast_source",
                    side_effect=RuntimeError("source reached"),
                ) as source:
                    for _ in range(2):
                        if announced is selected:
                            with self.assertRaisesRegex(RuntimeError, "source reached"):
                                _revalidate_cast_announcement(host, proposal, response)
                        else:
                            with self.assertRaises(CastProposalError) as caught:
                                _revalidate_cast_announcement(host, proposal, response)
                            self.assertEqual(caught.exception.reason, "stale_cast_declaration")
                            source.assert_not_called()
                        self.assertEqual(proposal.details, freeze_json(details))
                        self.assertEqual(response, {"cost_option": announced["id"]})
