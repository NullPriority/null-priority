from dataclasses import replace
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

import test_casting_spells_rules as fixture
from quorune.rules.casting import commit, proposal as cast
from quorune.rules.casting.spell_text import CAST_TEXT_FRAMES
from quorune.death_cast_permission_model import DEATH_CAST_CHOICE_FIELD


class Casting(TestCase):
    setUpClass = classmethod(fixture.CastingSpellRuleTests.setUpClass.__func__)
    tearDownClass = classmethod(fixture.CastingSpellRuleTests.tearDownClass.__func__)
    make_session = fixture.CastingSpellRuleTests.make_session

    def test_repair283_casting_Casting_payment(self):
        for version, drift in ((None, False), (1, False), (None, True), (1, True)):
            session = self.make_session(60107)
            engine = session.engine
            card = fixture.CastingSpellRuleTests.card(session, "A", "Sol Ring")
            engine.move_card(card.object_id, "hand", log=False)
            engine.state.cast_source_placement_version = version
            engine.state.target_announcement_timing_version = version
            engine.state.players["A"].mana_pool["C"] = 1
            request = cast.CastProposalRequest.from_submission("A", {"card": card.ref, "pay": "auto"})
            proposal = cast.build_cast_proposal(engine, request)
            response = request.response()
            if not drift:
                commit.commit_cast(engine, proposal, response)
                self.assertEqual(card.zone, "stack")
                continue
            original = commit._commit_cast_mana

            def pay(*args, **kwargs):
                result = original(*args, **kwargs)
                args[3]["pay"] = "changed"
                return result

            with patch.object(commit, "_commit_cast_mana", pay), self.assertRaises(cast.CastProposalError):
                commit._commit_cast_costs_and_stack(engine, proposal, response)

    def test_repair283_casting_Casting_provider(self):
        item = NS(controller="A", stack_id="s", card_object_id="c", semantic_key="k",
                  targets=[], modes=[], x_value=None, chosen_face=None,
                  context={"granted_improvise": True, "next_spell_payment_grants": ["improvise"],
                           DEATH_CAST_CHOICE_FIELD: {"source": "p"}, CAST_TEXT_FRAMES: ["one"]})
        card = NS(object_id="c", logical_object_id="v", zone="stack")
        host = NS(state=NS(cards={"c": card}, stack=[item]))
        owner = commit._PlacedSpell
        placed = owner(item, "v", "s", owner.capture(item))
        placed.validate(host, card)
        for key in tuple(item.context):
            old = item.context.pop(key)
            with self.assertRaises(cast.CastProposalError):
                placed.validate(host, card)
            item.context[key] = old

    def test_repair283_casting_Casting_joint(self):
        source = NS(ref="c", logical_object_id="v")
        req = cast.CastProposalRequest.from_submission("A", {"card": "c"})
        plan = (("targets", False), ("targets", True))
        for invalid in ({"B", "C"}, {"B": False}, 3):
            with self.assertRaises(ValueError):
                cast.AnnouncementRole.begin(req, source, "k", invalid, plan)
        role = cast.AnnouncementRole.begin(req, source, "k", iter("BC"), plan)
        role = role.answer("A", role.cursor, iter("ABC"), "opponent", "C")
        self.assertIsNone(role.prompt("C"))
        role = role.answer("A", role.cursor, iter("ABC"), "targets", {"a": ["x"]})
        forged = cast.freeze_json({"a": ["x"]})
        object.__setattr__(forged, "entries", forged.entries * 2)
        with self.assertRaises(ValueError):
            replace(role, answers=(forged,)).prompt("C")
        role = role.answer("C", role.cursor, iter("ABC"), "targets", {"b": ["y"]})
        host = NS(active_seats=iter("ABC"), pending_announcement=lambda *_: (role, "k"))
        bound = cast.bind_announcement(host, req, source, cast.CastProposalError)
        self.assertEqual(bound.response()["targets"], {"a": ["x"], "b": ["y"]})
