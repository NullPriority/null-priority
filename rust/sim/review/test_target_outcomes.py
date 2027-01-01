"""An alternate target must be present in the original offered domain."""
import unittest

from target_outcomes import align


class TargetTrials(unittest.TestCase):
    def setUp(self):
        players = [{"value": {"kind": "target", "target": {"kind": "player", "seat": s}}}
                   for s in (1, 2, 3)]
        slot = dict(id="target_0", options=players, selected=[players[0]])
        self.record = dict(actor=0, index=4, chosen_index=0,
                           review=dict(offers=[dict(source_name="Spell", slots=[slot])]),
                           command=dict(offer_id=8), step="PrecombatMain")
        self.probe = dict(index=4, actor=0, offer_id=8, original=0, size=3,
                          slot="target_0", branches=[
                              dict(candidate=1, stop="terminal", outcome={"winner": 0}),
                              dict(candidate=2, stop="budget", outcome=None),
                          ])

    def rows(self):
        return list(align(self.record, self.probe, "a01", {"winner": 1}))

    def test_budget_is_distinct_from_recovery(self):
        self.assertEqual([r["result"] for r in self.rows()], ["gained_win", "budget"])
        self.probe["branches"][0]["stop"] = "rejected"
        self.assertEqual(self.rows()[0]["result"], "rejected")

    def test_reject_incomplete_targets(self):
        self.probe["branches"].pop()
        with self.assertRaisesRegex(ValueError, "missing"):
            self.rows()

    def test_reject_forged_selection(self):
        self.probe["original"] = 1
        with self.assertRaisesRegex(ValueError, "wrong original"):
            self.rows()

    def test_hold_and_redirect_must_match_the_real_command(self):
        self.record["offer_kinds"] = ["DeclareAttackers"]
        slot = self.record["review"]["offers"][0]["slots"][0]
        slot.update(id="23:2", min=0, max=1)
        a, b, c = [item["value"] for item in slot["options"]]
        self.record["command"]["selection"] = dict(choices=[dict(slot=slot["id"], values=[a])])
        self.probe.update(kind="one_attacker",
                          changes=[{"slot": slot["id"], "from": a, "to": value}
                                   for value in (b, c, None)],
                          branches=[dict(candidate=i, stop="terminal", outcome={"winner": 1})
                                    for i in range(3)])
        self.assertEqual([r["kind"] for r in self.rows()], ["redirect", "redirect", "hold"])
        slot["min"] = 1
        with self.assertRaisesRegex(ValueError, "match command"):
            self.rows()
        slot["min"] = 0
        self.probe["branches"][2]["candidate"] = 0
        with self.assertRaisesRegex(ValueError, "repeated"):
            self.rows()
        self.record["command"]["selection"]["choices"][0]["values"] = [c]
        with self.assertRaisesRegex(ValueError, "match command"):
            self.rows()

    def test_reject_foreign_actor(self):
        self.probe["actor"] = 3
        with self.assertRaisesRegex(ValueError, "wrong decision"):
            self.rows()
