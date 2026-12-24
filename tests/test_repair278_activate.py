from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

from quorune.abilities import parse_activated_abilities
from quorune.rules.action_proposals import freeze_json
from quorune.rules.activation.model import ActivationProposalRequest, ActivationProposalError
from quorune.rules.activation.proposal import _BoundActivation, validate_activation_announcement
from quorune.rules.casting.proposal import AnnouncementRole


def ability(line):
    result, = parse_activated_abilities(card_name="Courier", oracle_text=line)
    return result


class ActivationTests(TestCase):
    def test_origins(self):
        self.assertEqual(ability("{1}: Draw a card.").zones, ("battlefield",))
        clause = " Activate only from your hand, from exile, or from your graveyard."
        text = "{1}: Draw a card." + clause
        self.assertEqual(ability(text).zones, ("hand", "exile", "graveyard"))
        exclusion = " This ability does not function in exile, in your graveyard, or on the battlefield."
        self.assertEqual(ability(text + exclusion).zones, ("hand",))
        cost = "Discard this card: Draw a card."
        self.assertEqual(ability(cost + clause).zones, ("hand",))
        with self.assertRaises(ValueError):
            ability(cost + " This ability does not function in your hand.")

    def test_sequence(self):
        end = " At the beginning of your next upkeep, return this card from your graveyard to your hand."
        self.assertEqual(ability("{1}: Draw a card. You gain 1 life." + end).zones, ("graveyard",))
        self.assertEqual(ability("{1}: Discard this card." + end).zones, ("battlefield",))

    def test_transcript(self):
        source = SimpleNamespace(ref="src", logical_object_id="inc")
        request = ActivationProposalRequest("A", "src", ("battlefield",), "ab1")
        active = ("A", "B", "C")
        role = AnnouncementRole.begin(request, source, "checkpoint", active[1:],
                                      (("targets", False), ("targets", True)))
        for actor, key, value in (("A", "opponent", "B"), ("A", "targets", ["one"]),
                                  ("B", "targets", ["two"])):
            role = role.answer(actor, role.cursor, active, key, value)
        merged = role.bind(request, source, role.checkpoint, active)
        selected = ability("{1}: Draw a card.")
        plan = _BoundActivation(seat="A", source_ref="src", source_object_id="obj",
                                source_zone="battlefield", ability_id="ab1", semantic_key=None,
                                mana_ability=False, requirements=freeze_json({}), incarnation="inc",
                                request=request, delegated=merged, selected=selected, role=role)
        response = merged.response()
        plan = replace(plan, seal=plan.announcement_hash(response))
        self.assertNotIn("checkpoint", str(plan.to_dict()))
        host = SimpleNamespace(active_seats=active, pending_announcement=lambda *_: (live, live.checkpoint))
        live = role
        validate_activation_announcement(plan, source, response, host=host, original=selected)
        for live in (replace(role, opponent="C"), replace(role, checkpoint="next"),
                     replace(role, answers=(freeze_json(["one", "two"]), freeze_json([])))):
            with self.assertRaisesRegex(ActivationProposalError, "changed after announcement"):
                validate_activation_announcement(replace(plan, role=live), source, response,
                                                 host=host, original=selected)
