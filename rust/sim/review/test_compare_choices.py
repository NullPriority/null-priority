from copy import deepcopy
import unittest

from compare_choices import choices
from scorecard import render


class ReviewContextTests(unittest.TestCase):
    def setUp(self):
        body = dict(name="Visible", object=dict(id=19, incarnation=4), face_down=False)
        players = [dict(seat=seat, battlefield=[body] if seat==0 else [], graveyard=[],
                        known_library_top=[], command=[], hand=[], exile=[]) for seat in range(2)]
        self.target = dict(kind="target", target=dict(kind="player",seat=1))
        self.record = dict(actor=0, decision_id=12, revision=10,
                           review=dict(position=dict(players=players,stack=[]),offers=[
                               dict(id=1, action=dict(kind="declare_attackers"), source_name=None,
                                    slots=[dict(id="19:4", options=[dict(value=self.target)])])]))
        self.command = dict(offer_id=1,pilot=0,decision_id=12,expected_revision=10,
                            selection=dict(choices=[dict(slot="19:4",values=[self.target])]))

    def test_origin_uses_current_visible_incarnation(self):
        self.assertEqual(choices(self.record, self.command)["targets"], ["Visible → seat 1"])
        body = self.record["review"]["position"]["players"][0]["battlefield"][0]
        body["object"]["incarnation"] = 3
        self.assertNotIn("Visible",str(choices(self.record, self.command)))
        body["object"]["incarnation"] = 4
        body["face_down"] = True
        self.assertNotIn("Visible",str(choices(self.record, self.command)))

    def test_no_foreign_hand_or_forged_choice(self):
        cmd = deepcopy(self.command)
        cmd["selection"]["choices"][0]["values"][0]["target"]["seat"] = 0
        with self.assertRaisesRegex(ValueError, "unissued"):
            choices(self.record, cmd)
        self.record["review"]["position"]["players"][1]["hand"] = [{"name":"hidden"}]
        with self.assertRaisesRegex(ValueError, "foreign"):
            choices(self.record, self.command)

    def test_render_keeps_source_text_inside_data_element(self):
        text = "</script><b>untrusted name</b>"
        self.assertNotIn(text, render({"rows":[text]}))
