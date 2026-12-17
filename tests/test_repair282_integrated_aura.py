import unittest
from types import SimpleNamespace
from unittest.mock import patch

from quorune.ability_fragments import ProtectionQualityKind, ProtectionSpec, ability_fragment_to_dict
from quorune.enchant_spec import AuraEnchantSubject, SimpleEnchantSpec, TypedEnchantSpec
from quorune.errors import GameRuleError
from quorune.model import CardInstance, PlayerState
from quorune.rules.batched_entry_choices import preflight_batch_auras


class BatchAuraTests(unittest.TestCase):
    def test_repair282_integrated_aura_BatchAuraTests_permanent(self):
        self.check_entry(False)

    def test_repair282_integrated_aura_BatchAuraTests_player(self):
        self.check_entry(True)

    def check_entry(self, player):
        aura = CardInstance("a", "A", "id1", "First", "p", "p", "hand")
        target = CardInstance("b", "B", "id2", "Second", "q", "q", "battlefield")
        state = SimpleNamespace(cards={"a": aura, "b": target}, players={"q": PlayerState("q", "Seat")})
        row = {"category": "player", "ref": "q"} if player else {"card": target, "ref": "B"}
        spec = TypedEnchantSpec(AuraEnchantSubject.PLAYER) if player else SimpleEnchantSpec("creature")
        protection = ProtectionSpec(ProtectionQualityKind.CARD_TYPE, "artifact")
        protected = {"type_line": "Creature", "keywords": ["Protection"],
                     "ability_fragments": [ability_fragment_to_dict(protection)]}
        original = {"type_line": "Enchantment — Aura"}
        host = SimpleNamespace(
            state=state, _require_seat=lambda seat: None,
            _compiled_enchant_spec=lambda *args, **kwargs: spec,
            _effective_card_data=lambda card: original if card is aura else protected,
            _target_candidate_rows=lambda *_: [row],
            _target_row_matches=lambda *args, **kwargs: True,
        )
        changes = (("a", "battlefield"),)
        replacement = SimpleNamespace(destination="battlefield", event=SimpleNamespace(payload={}))

        def check(data, capture):
            return preflight_batch_auras(
                host, changes, {"a": replacement}, {"a": data}, {}, {"a": row["ref"]},
                False, capture_choices=capture,
            )

        with patch("quorune.target_protection_engine_adapter.current_player_protection_characteristics",
                   return_value=protected):
            projected = {"type_line": "Artifact Enchantment — Aura"}
            for capture in (True, False):
                self.assertEqual(changes, check(original, capture))
            self.assertEqual((), check(projected, False))
            with self.assertRaisesRegex(GameRuleError, "selected Aura attachment changed"):
                check(projected, True)
        self.assertEqual("hand", aura.zone)
        self.assertIsNone(aura.attached_to)
