from damage_replacement_support import DamageReplacementPipelineBase
from quorune.ability_fragments import ability_fragment_to_dict
from quorune.attachments import attach_to_player, current_attached_player_seat, attachment_target_ref
from quorune.attachment_references import AttachmentReferenceKind, capture_source_attachment_snapshot
from quorune.aura import parse_simple_enchant_line
from quorune.aura.model import AuraRuleError
from quorune.aura.runtime import prepare_aura_entry, commit_aura_entry_attachment
from quorune.damage import resolve_damage_batch
from quorune.effect_runtime.objects_stack_and_tokens import _apply_create_token
from quorune.effect_runtime.zones_and_attachments import _attachment_target_is_legal
from quorune.rules.attachment_actions import equipment_attachment_is_legal


class PermanentTests(DamageReplacementPipelineBase):
    def setUp(self):
        super().setUp()
        self.engine = self.session(274301, players=4).engine
        self.body = self.add_permanent(self.engine, seat="B", name="White Knight", ref="body-274")

    def artifact(self, subtype, target=None):
        ref, = self.engine.create_token(
            "A", name="Watch", characteristics={"type_line": "Token Artifact — " + subtype},
            aura_target_ref=target,
        )
        return self.engine._resolve_object("A", ref, zones={"battlefield"})

    def test_equipment(self):
        body = self.body
        for ref in ("missing", "C", ""):
            self.assertIsNone(self.artifact("Equipment", ref).attached_to)
        gear = self.artifact("Equipment", body.ref)
        self.assertEqual(body.object_id, gear.attached_to)
        self.assertEqual([gear.object_id], body.attachments)
        body.controller = "C"
        self.assertEqual("A", gear.controller)
        self.assertTrue(equipment_attachment_is_legal(self.engine, gear, body))
        self.assertFalse(equipment_attachment_is_legal(self.engine, gear, gear))
        body.phased_out = True
        self.assertFalse(equipment_attachment_is_legal(self.engine, gear, body))
        self.assertEqual([gear.object_id], body.attachments)

    def test_fortification(self):
        fort = self.artifact("Fortification")
        land = self.add_permanent(self.engine, seat="C", name="Island", ref="land-274")

        def legal(target):
            return _attachment_target_is_legal(self.engine, fort, target, attachment_kind="fortification")

        self.assertFalse(legal(self.body))
        self.assertTrue(legal(land))
        fort.phased_out = True
        self.assertFalse(legal(land))

    def test_references(self):
        source = self.artifact("Equipment", self.body.ref)
        cards = self.engine.state.cards
        players = self.engine.state.players
        for kind in (AttachmentReferenceKind.ENCHANTED, AttachmentReferenceKind.FORTIFIED):
            snapshot = capture_source_attachment_snapshot(cards, source, kind)
            self.assertEqual(self.body.ref, snapshot.attached_object.reference)
        self.body.attachments.append(source.object_id)
        self.assertIsNone(attachment_target_ref(cards, players, source))
        self.assertIsNone(capture_source_attachment_snapshot(
            cards, source, AttachmentReferenceKind.EQUIPPED).attached_object)
        self.body.attachments.pop()
        attach_to_player(cards, players, source, "D", source_timestamp=99)
        self.assertEqual("D", current_attached_player_seat(source, players))
        players["D"].attachments.append(source.object_id)
        self.assertIsNone(current_attached_player_seat(source, players))

    def test_aura(self):
        spec = parse_simple_enchant_line("Enchant creature")

        def create(ref):
            return _apply_create_token(self.engine, {
                "name": "Watch", "aura_target_ref": ref, "characteristics": {
                    "type_line": "Token Enchantment — Aura", "colors": ["U"],
                    "oracle_text": "Enchant creature",
                    "ability_fragments": [ability_fragment_to_dict(spec)],
                },
            }, actor="A", operation="create_token", reason="entry")

        self.assertEqual([], create(None))
        self.assertEqual([], create("missing"))
        ref, = create(self.body.ref)
        aura = self.engine._resolve_object("A", ref, zones={"battlefield"})
        other = self.add_permanent(self.engine, seat="C", name="White Knight", ref="other-274")
        plan = prepare_aura_entry(self.engine, aura, spec=spec, controller="A",
                                  target_ref=other.ref, resolving_as_spell=False)
        aura.phased_out = True
        with self.assertRaises(AuraRuleError):
            commit_aura_entry_attachment(self.engine, aura, plan)
        self.assertEqual([aura.object_id], self.body.attachments)
        self.assertFalse(other.attachments)

    def test_repair274_permanents_PermanentTests_damage(self):
        source = self.add_permanent(self.engine, seat="C", name="White Knight", ref="hit-274")
        for index in (1, 2):
            proposal = self.proposal(self.engine, source=source, target=self.body, amount=1,
                                     event_id=f"damage:274:{index}")
            self.assertEqual(1, resolve_damage_batch(self.engine, (proposal,)).dealt_amount)
            self.engine._stabilize()
            if index == 1:
                self.assertEqual(1, self.body.marked_damage)
                self.assertEqual("battlefield", self.body.zone)
        self.assertEqual("graveyard", self.body.zone)
        self.assertEqual(0, self.body.marked_damage)
