import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from quorune.characteristic_evaluation import type_parts
from quorune.effect_runtime import zones_and_attachments as zones
from quorune.model import CardInstance
from quorune.rules.attachment_actions import equipment_attachment_is_legal


class AttachmentEligibilityTests(unittest.TestCase):
    def setUp(self):
        self.source = CardInstance("a", "A1", "oa", "Aura", "A", "A", "battlefield")
        self.body = CardInstance("b", "B1", "ob", "Body", "B", "B", "graveyard")
        self.source.attached_to = "b"
        self.body.attachments = ["a"]
        self.line = "Enchantment — Aura"
        self.host = SimpleNamespace(
            state=SimpleNamespace(cards={"a": self.source, "b": self.body}, players={}),
            _type_parts=type_parts,
            _effective_card_data=lambda obj: {"type_line": self.line if obj is self.source else "Creature Land"},
            _resolve_object=lambda *args, **kwargs: self.source,
            _next_zone_timestamp=Mock(return_value=7), _log=Mock(),
        )

    def replay(self, line):
        def move(*args, **kwargs):
            self.body.zone = "battlefield"
            self.body.attachments.clear()
            self.source.attached_to = None
            self.line = line

        self.host.move_card = move
        with patch.object(zones, "read_characteristic_field", return_value="Creature"):
            zones._apply_reanimate_attached_creature_aura(
                self.host, {"aura": "A1"}, actor="A", operation="reanimate_attached_creature_aura",
                reason="return",
            )

    def test_legacy_return(self):
        self.replay(self.line)
        self.assertEqual(self.body.attachments, ["a"])
        self.assertEqual(self.source.attached_to, "b")

    def test_changed_source(self):
        for kind in ("Battle", "Creature"):
            self.replay(kind + " Enchantment — Aura")
            self.assertIsNone(self.source.attached_to)
            self.assertFalse(self.body.attachments)
            self.host._next_zone_timestamp.assert_not_called()
            self.body.zone = "graveyard"
            self.body.attachments = ["a"]
            self.source.attached_to = "b"

    def test_mixed_kinds(self):
        self.body.zone = "battlefield"
        self.line = "Artifact Enchantment Creature — Aura Equipment"
        with patch("quorune.rules.reconfigure.source_has_reconfigure", return_value=True) as check:
            self.assertFalse(equipment_attachment_is_legal(self.host, self.source, self.body))
            check.assert_not_called()
        self.line = "Artifact Battle — Fortification"
        self.assertFalse(zones._attachment_target_is_legal(
            self.host, self.source, self.body, attachment_kind="fortification",
        ))
