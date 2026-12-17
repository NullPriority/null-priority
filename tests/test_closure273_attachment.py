import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from quorune.aura.model import AuraEntryChoiceRequired, AuraEntryOutcome, AuraRuleError, SimpleEnchantSpec
from quorune.aura.runtime import commit_aura_entry_attachment, prepare_aura_entry
from quorune.model import CardInstance, PlayerState


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        self.aura = CardInstance("a", "A1", "oa", "Aura", "A", "A", "hand")
        self.target = CardInstance("b", "B1", "ob", "Body", "B", "B", "battlefield")
        self.line = "Enchantment — Aura"
        self.host = SimpleNamespace(
            state=SimpleNamespace(cards={"a": self.aura, "b": self.target},
                                  players={"B": PlayerState("B", "Bob")}),
            _effective_card_data=lambda card: {"type_line": self.line},
            _target_candidate_rows=lambda *_: [{"card": obj, "ref": obj.ref}
                                               for obj in (self.aura, self.target)],
            _target_row_matches=lambda *args, **kwargs: True,
            _next_zone_timestamp=Mock(return_value=5),
        )
        guard = patch("quorune.aura.runtime._protection_allows_attachment", return_value=True)
        guard.start()
        self.addCleanup(guard.stop)

    def plan(self, ref):
        return prepare_aura_entry(self.host, self.aura, spec=SimpleEnchantSpec("creature"),
                                  controller="A", target_ref=ref, resolving_as_spell=False)

    def test_closure273_attachment_AttachmentTests_incarnation(self):
        with self.assertRaises(AuraEntryChoiceRequired) as choice:
            self.plan(None)
        self.assertEqual(choice.exception.plan.legal_target_refs, ("B1",))
        self.assertEqual(self.plan("").outcome, AuraEntryOutcome.REMAIN_IN_ZONE)
        plan = self.plan("B1")
        self.target.zone_change_counter += 2
        self.aura.zone = "battlefield"
        with self.assertRaises(AuraRuleError):
            commit_aura_entry_attachment(self.host, self.aura, plan)
        self.host._next_zone_timestamp.assert_not_called()
        self.assertIsNone(self.aura.attached_to)
        self.assertEqual(self.target.attachments, [])
        commit_aura_entry_attachment(self.host, self.aura, self.plan("B1"))
        self.assertEqual(self.target.attachments, ["a"])
        self.assertEqual(self.aura.attached_to, "b")

    def test_source_types(self):
        self.assertEqual(self.plan("A1").outcome, AuraEntryOutcome.REMAIN_IN_ZONE)
        plan = self.plan("B1")
        self.aura.zone = "battlefield"
        for kind in ("Battle", "Creature"):
            self.line = kind + " Enchantment — Aura"
            self.assertEqual(self.plan("B1").outcome, AuraEntryOutcome.REMAIN_IN_ZONE)
            with self.assertRaises(AuraRuleError):
                commit_aura_entry_attachment(self.host, self.aura, plan)
        self.host._next_zone_timestamp.assert_not_called()
        self.assertEqual(self.target.attachments, [])

    def test_player_battle(self):
        from quorune.aura import parse_enchant_line

        self.host._target_candidate_rows = lambda *_: [{"category": "player", "ref": "B"}]
        with patch("quorune.aura.runtime.player_protection_allows_attachment", return_value=True):
            def player_plan():
                return prepare_aura_entry(self.host, self.aura, spec=parse_enchant_line("Enchant opponent"),
                                          controller="A", target_ref="B", resolving_as_spell=False)

            plan = player_plan()
            self.assertEqual(plan.outcome, AuraEntryOutcome.ENTER_ATTACHED)
            self.line = "Battle Enchantment — Aura"
            self.aura.zone = "stack"
            self.assertEqual(player_plan().outcome, AuraEntryOutcome.MOVE_TO_GRAVEYARD)
            self.aura.zone = "battlefield"
            with self.assertRaises(AuraRuleError):
                commit_aura_entry_attachment(self.host, self.aura, plan)
            self.assertEqual(self.host.state.players["B"].attachments, [])
