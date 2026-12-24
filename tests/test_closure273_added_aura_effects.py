"""Resolution checks against authoritative multiplayer attachment relations."""
import unittest

import test_aura_targeting_entry as fixtures


class AttachmentResolutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.first, cls.second = fixtures.load_assets()
        cls.addClassCleanup(cls.db.close)

    def setUp(self):
        game = fixtures.make_session(self.db, self.first, self.second, players=4,
                                     seed=273304, auto_pass_empty=False)
        fixtures.keep_all(game)
        self.engine = game.engine

    def token(self, name, line, seat="A"):
        ref, = self.engine.create_token(seat, name=name, characteristics={
            "type_line": "Token " + line, "power": "2", "toughness": "2",
        })
        return self.engine._resolve_object("A", ref)

    def move(self, source, target, kind):
        return self.engine.apply_effect({"op": "attach", "source": source.ref,
                                         "target": target, "attachment_kind": kind}, actor="A")

    def test_player_move_rechecks_protection_before_removing_old_link(self):
        spec = fixtures.TypedEnchantSpec(subject=fixtures.AuraEnchantSubject.PLAYER)
        ref, = self.engine.create_token("A", name="Tether", characteristics={
            "type_line": "Token Enchantment — Aura", "oracle_text": "Enchant player",
            "ability_fragments": [fixtures.ability_fragment_to_dict(spec)],
        }, aura_target_ref="B")
        aura = self.engine._resolve_object("A", ref)
        players = self.engine.state.players
        self.move(aura, "C", "aura")
        self.assertNotIn(aura.object_id, players["B"].attachments)
        self.assertEqual("player:C", aura.attached_to)
        stamp = aura.zone_timestamp
        players["D"].stats["protection_from_everything_until_next_turn"] = True
        for seat in ("D", "C"):
            self.move(aura, seat, "aura")
            self.assertEqual(("player:C", stamp), (aura.attached_to, aura.zone_timestamp))
            self.assertEqual([aura.object_id], players["C"].attachments)
            self.assertNotIn(aura.object_id, players["D"].attachments)

    def test_fortification_accepts_creature_land_and_rejects_nonland(self):
        fort = self.token("Gate", "Artifact — Fortification")
        grove = self.token("Grove", "Land Creature — Forest Dryad")
        body = self.token("Bear", "Creature — Bear")
        self.move(fort, grove.ref, "fortification")
        self.assertEqual(grove.object_id, fort.attached_to)
        stamp = fort.zone_timestamp
        self.move(fort, body.ref, "fortification")
        self.assertEqual((grove.object_id, stamp), (fort.attached_to, fort.zone_timestamp))
        self.assertEqual([fort.object_id], grove.attachments)
        mobile = self.token("Mobile", "Artifact Creature — Fortification")
        self.move(mobile, grove.ref, "fortification")
        self.assertIsNone(mobile.attached_to)

    def test_independent_effect_can_attach_equipment_across_control(self):
        gear = self.token("Glove", "Artifact — Equipment")
        body = self.token("Bear", "Creature — Bear", "B")
        self.assertIsNone(gear.attached_to)
        self.move(gear, body.ref, "equipment")
        self.assertEqual(body.object_id, gear.attached_to)
        self.move(gear, gear.ref, "equipment")
        self.assertEqual([gear.object_id], body.attachments)
        self.assertEqual(body.object_id, gear.attached_to)

    def test_batch_checks_every_subtype_before_offering_move(self):
        from quorune.effect_runtime.controlled_attachment_batch import eligible_equipment_for_creature

        gear = self.token("Rampart", "Artifact — Equipment Fortification")
        grove = self.token("Grove", "Land Creature — Forest Dryad")
        bear = self.token("Bear", "Creature — Bear")
        for target, valid in ((grove, True), (bear, False)):
            _, offered = eligible_equipment_for_creature(self.engine, "A", target.ref)
            self.assertEqual(valid, gear.ref in offered)
        self.assertIsNone(gear.attached_to)
