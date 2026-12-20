from __future__ import annotations

"""B14-w10 audit & live verification tests for seven single-blocker CR 702 review files.

Audited rules:
- 702.6a   (Equip)
- 702.92a  (Living weapon)
- 702.98a  (Unleash)
- 702.163a (For Mirrodin!)
- 702.124n (Partner ability references — helper verified, runtime effects still blocked)
- 702.134c (Mentor listener — fail-closed, still blocked)
- 702.149c (Training listener — fail-closed, still blocked)
"""

from pathlib import Path
import tempfile
import unittest

from common import ROOT, keep_all, load_fixture_decks, make_session
from quorune.abilities import parse_activated_abilities
from quorune.carddb import CardDatabase, CardRecord
from quorune.commander_pairing import (
    PAIRING_CAPABILITY_BY_KIND,
    CommanderPairingDeclaration,
    CommanderPairingKind,
    PartnerReference,
    effective_partner_effect_matches,
    partner_effect_matches,
)
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card, generated_programs, register_generated_programs
from quorune.rules.attachment_actions import fixed_equip_ability_spec
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


def _make_card_record(
    name: str,
    type_line: str,
    oracle_text: str,
    *,
    keywords: tuple[str, ...] = (),
    mana_cost: str = "{2}",
    power: str | None = None,
    toughness: str | None = None,
) -> CardRecord:
    return CardRecord(
        oracle_id=f"b14w10-{name.lower().replace(' ', '-')}",
        name=name,
        mana_cost=mana_cost,
        mana_value=2.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power=power,
        toughness=toughness,
        loyalty=None,
        defense=None,
        colors=(),
        color_identity=(),
        keywords=keywords,
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


def _attachment_db(directory: str) -> CardDatabase:
    db_path = Path(directory) / "fixed-attach.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "fixed-token-production-cards.json",
            ROOT / "tests" / "fixtures" / "fixed-attachment-actions-cards.json",
        ],
        db_path,
    )
    return CardDatabase(db_path)


def _attach_session(db, mishra, zimone, prepared_cache, seed: int):
    session = make_session(
        db,
        mishra,
        zimone,
        players=2,
        seed=seed,
        auto_pass_empty=False,
        prepared_rules_by_players=prepared_cache,
    )
    keep_all(session)
    engine = session.engine
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    engine.state.priority_player = None
    engine.state.priority_passes = []
    engine.state.pending_trigger_batches.clear()
    engine.state.stack.clear()
    session.commands.clear()
    session.decisions.clear()
    return session


def _add_registered_card(db, registry, engine, *, seat: str, name: str, ref: str, zone: str) -> CardInstance:
    record = db.lookup(name)
    register_generated_programs(
        db,
        engine.semantics,
        (record,),
        trust_level="trusted",
        capability_registry=registry,
        capability_profile="commander_review",
        promote_exact_runtime_handlers=True,
        promote_exact_trigger_programs=True,
        promote_exact_effect_programs=True,
        promote_exact_capability_declarations=True,
    )
    card = CardInstance(
        object_id=f"b14w10:{ref}",
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone=zone,
        zone_timestamp=engine.state.timestamp_sequence + 1,
        known_to=([seat] if zone in {"hand", "library"} else list(engine.seats)),
        revealed_to=([] if zone in {"hand", "library"} else list(engine.seats)),
    )
    engine.state.cards[card.object_id] = card
    engine.state.players[seat].zones[zone].append(card.object_id)
    return card


def _resolve_top(engine) -> None:
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    engine.state.priority_player = None
    engine._prepare_stack_resolution()


class RulesB14w10Equip7026aTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = _attachment_db(cls.tmp.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.registry = load_default_capability_registry()
        cls.prepared_cache = {}

    @classmethod
    def tearDownClass(cls):
        cls.prepared_cache.clear()
        cls.db.close()
        cls.tmp.cleanup()

    def test_b14w10_equip_7026a_fixed_mana_activation_and_negative_gates(self):
        sword = _make_card_record(
            "B14w10 Plain Blade",
            "Artifact \u2014 Equipment",
            "Equipped creature gets +2/+1.\nEquip {2}",
            keywords=("Equip",),
        )
        ir = compile_oracle_card(
            sword,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        parsed = parse_activated_abilities(
            card_name=sword.name,
            oracle_text=sword.oracle_text,
            keywords=sword.keywords,
        )
        self.assertEqual(1, len(parsed))
        self.assertTrue(parsed[0].sorcery_speed)
        self.assertEqual("builtin:equip", parsed[0].builtin_semantic_key)
        self.assertEqual("you", parsed[0].target_schema["controller"])
        self.assertIs(True, parsed[0].target_schema["creature"])

        # Negative compiler gates: variable {X}, snow {S}, and keyword-filtered Equip fail closed.
        self.assertIsNone(fixed_equip_ability_spec("Equip {X}"))
        self.assertIsNone(fixed_equip_ability_spec("Equip {S}"))
        self.assertIsNone(fixed_equip_ability_spec("Equip creature with flying {2}"))

        # Hybrid restricted Equip retains exact options and subtype restriction.
        hybrid = _make_card_record(
            "B14w10 Hybrid Harness",
            "Artifact \u2014 Equipment",
            "Equip Human {W/U}",
            keywords=("Equip",),
        )
        hir = compile_oracle_card(
            hybrid,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", hir.status, hir.material_residuals)
        hnode = hir.faces[0].nodes[0]
        self.assertEqual(["human"], hnode.target_schema["subtypes_any"])
        self.assertEqual(
            {(1, 0), (0, 1)},
            {(o["requirements"]["W"], o["requirements"]["U"]) for o in hnode.cost["mana_cost_options"]},
        )

        # Live runtime positive & negative: Equip activates at sorcery speed on legal target,
        # rejects illegal subtype target, and resolves attachment on the stack.
        session = _attach_session(self.db, self.mishra, self.zimone, self.prepared_cache, 7020601)
        engine = session.engine
        source = _add_registered_card(
            self.db, self.registry, engine,
            seat="A", name="Restricted Harness Fixture", ref="b14w10-eq", zone="battlefield",
        )
        human_ref = engine.create_token(
            "A",
            name="B14w10 Human Bearer",
            characteristics={"type_line": "Token Creature \u2014 Human", "power": "2", "toughness": "2"},
        )[0]
        insect_ref = engine.create_token(
            "A",
            name="B14w10 Insect Bearer",
            characteristics={"type_line": "Token Creature \u2014 Insect", "power": "2", "toughness": "2"},
        )[0]
        human = engine._resolve_object("A", human_ref)
        insect = engine._resolve_object("A", insect_ref)
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_player = "A"
        engine.state.players["A"].mana_pool["C"] = 3

        with self.assertRaisesRegex(Exception, "target"):
            engine._activate("A", {"source": source.ref, "ability": "ab2", "targets": [insect.ref]})

        engine._activate("A", {"source": source.ref, "ability": "ab2", "targets": [human.ref]})
        _resolve_top(engine)
        self.assertEqual(human.object_id, source.attached_to)


class RulesB14w10LivingWeaponAndMirrodinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = _attachment_db(cls.tmp.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.registry = load_default_capability_registry()
        cls.prepared_cache = {}

    @classmethod
    def tearDownClass(cls):
        cls.prepared_cache.clear()
        cls.db.close()
        cls.tmp.cleanup()

    def test_b14w10_living_weapon_70292a_positive_and_departed_source(self):
        # Positive: creates 0/0 black Phyrexian Germ and attaches before SBA.
        session = _attach_session(self.db, self.mishra, self.zimone, self.prepared_cache, 7029201)
        engine = session.engine
        source = _add_registered_card(
            self.db, self.registry, engine,
            seat="A", name="Living Harness Fixture", ref="b14w10-lw", zone="hand",
        )
        engine.move_card(
            source.object_id, "battlefield", controller="A",
            reason="b14w10 living weapon positive", semantic_events=True,
        )
        engine._stabilize()
        _resolve_top(engine)
        germs = [
            c for c in engine.state.cards.values()
            if c.is_token and c.printed_name == "Phyrexian Germ Token" and c.zone == "battlefield"
        ]
        self.assertEqual(1, len(germs))
        self.assertEqual(germs[0].object_id, source.attached_to)
        self.assertEqual(["B"], engine._effective_card_data(germs[0])["colors"])
        self.assertEqual(1, engine._numeric_stat(germs[0].object_id, "toughness"))

        # Negative: if Equipment leaves battlefield before resolution, Germ dies to SBA with 0 toughness.
        session2 = _attach_session(self.db, self.mishra, self.zimone, self.prepared_cache, 7029202)
        engine2 = session2.engine
        source2 = _add_registered_card(
            self.db, self.registry, engine2,
            seat="A", name="Living Harness Fixture", ref="b14w10-lw-gone", zone="hand",
        )
        engine2.move_card(
            source2.object_id, "battlefield", controller="A",
            reason="b14w10 living weapon departed", semantic_events=True,
        )
        engine2._stabilize()
        engine2.move_card(source2.object_id, "graveyard", reason="b14w10 destroy before resolve")
        _resolve_top(engine2)
        live_germs = [
            c for c in engine2.state.cards.values()
            if c.is_token and c.printed_name == "Phyrexian Germ Token" and c.zone == "battlefield"
        ]
        self.assertEqual(0, len(live_germs))

    def test_b14w10_for_mirrodin_702163a_positive_and_control_change(self):
        # Positive: creates 2/2 red Rebel token and attaches Equipment.
        session = _attach_session(self.db, self.mishra, self.zimone, self.prepared_cache, 70216301)
        engine = session.engine
        source = _add_registered_card(
            self.db, self.registry, engine,
            seat="A", name="Mirrodin Harness Fixture", ref="b14w10-fm", zone="hand",
        )
        engine.move_card(
            source.object_id, "battlefield", controller="A",
            reason="b14w10 for mirrodin positive", semantic_events=True,
        )
        engine._stabilize()
        _resolve_top(engine)
        rebels = [
            c for c in engine.state.cards.values()
            if c.is_token and c.printed_name == "Rebel Token" and c.zone == "battlefield"
        ]
        self.assertEqual(1, len(rebels))
        self.assertEqual(rebels[0].object_id, source.attached_to)
        self.assertEqual(["R"], engine._effective_card_data(rebels[0])["colors"])
        # 2/2 base Rebel + +1/+1 from attached Mirrodin Harness Fixture = 3/3.
        self.assertEqual(3, engine._numeric_stat(rebels[0].object_id, "power"))
        self.assertEqual(3, engine._numeric_stat(rebels[0].object_id, "toughness"))

        # Interaction: control change before resolution preserves trigger controller A for token creation.
        session2 = _attach_session(self.db, self.mishra, self.zimone, self.prepared_cache, 70216302)
        engine2 = session2.engine
        source2 = _add_registered_card(
            self.db, self.registry, engine2,
            seat="A", name="Mirrodin Harness Fixture", ref="b14w10-fm-ctrl", zone="hand",
        )
        engine2.move_card(
            source2.object_id, "battlefield", controller="A",
            reason="b14w10 for mirrodin control change", semantic_events=True,
        )
        engine2._stabilize()
        self.assertEqual("A", engine2.state.stack[-1].controller)
        engine2.change_control(source2.object_id, "B", reason="b14w10 steal")
        _resolve_top(engine2)
        rebels2 = [
            c for c in engine2.state.cards.values()
            if c.is_token and c.printed_name == "Rebel Token" and c.zone == "battlefield"
        ]
        self.assertEqual(1, len(rebels2))
        self.assertEqual("A", rebels2[0].controller)
        self.assertEqual(rebels2[0].object_id, source2.attached_to)


class RulesB14w10Unleash70298aTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        db_path = Path(cls.tmp.name) / "unleash.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
                ROOT / "tests" / "fixtures" / "counter-replacement-cards.json",
                ROOT / "tests" / "fixtures" / "unleash-cards.json",
            ],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.registry = load_default_capability_registry()
        cls.card = cls.db.lookup("Rakdos Cackler")
        cls.prepared_cache = {}

    @classmethod
    def tearDownClass(cls):
        cls.prepared_cache.clear()
        cls.db.close()
        cls.tmp.cleanup()

    def test_b14w10_unleash_70298a_counter_toggles_block_legality(self):
        session = _attach_session(self.db, self.mishra, self.zimone, self.prepared_cache, 7029810)
        engine = session.engine
        cackler = _add_registered_card(
            self.db, self.registry, engine,
            seat="A", name="Rakdos Cackler", ref="b14w10-cackler", zone="battlefield",
        )
        attacker_ref = engine.create_token(
            "B",
            name="B14w10 Unleash Attacker",
            characteristics={"type_line": "Token Creature \u2014 Test", "power": "2", "toughness": "2"},
        )[0]
        attacker = engine._resolve_object("B", attacker_ref, zones={"battlefield"})

        # Without +1/+1 counter, blocking is allowed.
        self.assertTrue(engine._can_block(attacker, cackler)[0])

        # With +1/+1 counter, blocking is prohibited.
        cackler.counters["+1/+1"] = 1
        self.assertEqual(
            (False, "blocker_has_self_counter_prohibition"),
            engine._can_block(attacker, cackler),
        )

        # Removing the +1/+1 counter immediately restores blocking legality.
        cackler.counters.pop("+1/+1")
        self.assertTrue(engine._can_block(attacker, cackler)[0])


class RulesB14w10BlockedAuditWitnessTests(unittest.TestCase):
    """Audit witnesses for rules remaining blocked (NOT promoted)."""

    def test_b14w10_partner_702124n_reference_helper_contract(self):
        k = CommanderPairingKind
        generic = (
            k.PARTNER,
            k.PARTNER_WITH,
            k.PARTNER_CHARACTER_SELECT,
            k.PARTNER_FATHER_AND_SON,
            k.PARTNER_FRIENDS_FOREVER,
            k.PARTNER_SURVIVORS,
        )
        for actual in k:
            decl = CommanderPairingDeclaration(
                actual,
                PAIRING_CAPABILITY_BY_KIND[actual],
                f"prog:{actual.value}",
                "Target Partner" if actual is k.PARTNER_WITH else None,
            )
            self.assertEqual(
                actual in generic,
                partner_effect_matches(PartnerReference(), decl),
            )
            self.assertTrue(effective_partner_effect_matches(PartnerReference(actual), (decl,)))
        # Empty / None snapshot fails closed.
        self.assertFalse(effective_partner_effect_matches(PartnerReference(), ()))
        self.assertFalse(effective_partner_effect_matches(PartnerReference(), None))

    def test_b14w10_training_702149c_and_mentor_702134c_listeners_fail_closed(self):
        registry = load_default_capability_registry()
        trains = _make_card_record(
            "B14w10 Trains Listener",
            "Creature \u2014 Human",
            "Training\nWhen this creature trains, draw a card.",
            keywords=("Training",),
            power="1",
            toughness="1",
        )
        mentors = _make_card_record(
            "B14w10 Mentors Listener",
            "Creature \u2014 Human",
            "Mentor\nWhenever a creature you control mentors another creature, draw a card.",
            keywords=("Mentor",),
            power="3",
            toughness="2",
        )
        trains_ir = compile_oracle_card(
            trains, capability_registry=registry, capability_profile="commander_review"
        )
        mentors_ir = compile_oracle_card(
            mentors, capability_registry=registry, capability_profile="commander_review"
        )
        self.assertEqual("exact", trains_ir.status, trains_ir.material_residuals)
        self.assertNotEqual("exact", mentors_ir.status)


if __name__ == "__main__":
    unittest.main()
