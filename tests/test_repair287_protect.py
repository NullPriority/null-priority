from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.rules import attachment_actions as actions


class AttachmentChoice(TestCase):
    def test_preserve_instruction(self):
        host = SimpleNamespace(state=SimpleNamespace(cards={}))
        for constructor in (actions.entry_equipment_attachment_effect,
                            actions.entering_equipment_attachment_effect,
                            actions.entry_aura_reattachment_effect):
            instruction = constructor()
            raw = {"effects": [instruction]}
            resolved = {"effects": [dict(instruction, source="S", target="T")]}
            self.assertTrue(actions.unavailable_optional_attachment(host, raw, resolved))
            other = (actions.entry_aura_reattachment_effect if constructor != actions.entry_aura_reattachment_effect
                     else actions.entry_equipment_attachment_effect)
            resolved["effects"] = [dict(other(), source="S", target="T")]
            with self.assertRaisesRegex(ValueError, "changed instruction"):
                actions.unavailable_optional_attachment(host, raw, resolved)

    def test_optional_dual_aura(self):
        def card(ref, line):
            return SimpleNamespace(object_id=ref, ref=ref, zone="battlefield", phased_out=False,
                                   controller="A", line=line)

        source = card("S", "artifact enchantment aura equipment fortification")
        target = card("T", "creature land")
        host = SimpleNamespace(state=SimpleNamespace(cards={"S": source, "T": target}),
                               _effective_card_data=lambda obj: {"type_line": obj.line},
                               _compiled_enchant_spec=lambda obj: object(),
                               _type_parts=lambda line: (set(line.split()), set(line.split()), set()))
        raw = actions.entry_aura_reattachment_effect()
        def unavailable():
            return actions.unavailable_optional_attachment(
                host, {"effects": [raw]}, {"effects": [dict(raw, source="S", target="T")]})

        from quorune.protection import ProtectionVerdict
        with (patch("quorune.characteristic_read_frames.read_characteristic_field",
                    side_effect=lambda h, obj, field: obj.line),
              patch("quorune.aura.legal_aura_target_refs", return_value=("T",)),
              patch("quorune.target_protection_engine_adapter.protection_verdict_for_ref",
                    return_value=ProtectionVerdict.ALLOWED) as protection):
            self.assertFalse(unavailable())
            target.line = "creature"
            self.assertTrue(unavailable())
            target.line = "creature land"
            protection.return_value = ProtectionVerdict.BLOCKED
            self.assertTrue(unavailable())
