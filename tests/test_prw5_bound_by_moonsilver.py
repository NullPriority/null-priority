"""PRW5: Bound by Moonsilver cant_transform declaration restriction (static Aura)."""

import scenario_protocol_fixture as scenario
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
import test_activated_self_transform as transform
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.declaration_fragments import DeclarationObjectPredicate, DeclarationRestrictionTemplate
from quorune.deck import DeckDefinition, DeckEntry
from quorune.native_rules import native
from quorune.oracle_ir import compile_oracle_card
from quorune.permanent_transform import transform_permanent
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


PROFILE = "commander_review"
BOUND_BY_MOONSILVER = {
    "oracle_id": "prw5-bound-by-moonsilver",
    "name": "Bound by Moonsilver",
    "mana_cost": "{2}{W}",
    "cmc": 3.0,
    "type_line": "Enchantment — Aura",
    "oracle_text": (
        "Enchant creature\n"
        "Enchanted creature can't attack, block, or transform.\n"
        "Sacrifice another permanent: Attach this Aura to target creature. "
        "Activate only as a sorcery and only once each turn."
    ),
    "colors": ["W"],
    "color_identity": ["W"],
    "keywords": ["Enchant"],
    "layout": "normal",
    "released_at": "2016-04-08",
    "legalities": {"commander": "legal"},
}


class BoundByMoonsilverTests(unittest.TestCase):
    session = transform.ActivatedTransformRuntimeTests.session
    add = transform.ActivatedTransformRuntimeTests.add
    checkpoint = transform.ActivatedTransformRuntimeTests.checkpoint
    replay = transform.ActivatedTransformRuntimeTests.replay
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        tmp = Path(directory.name)
        aura_path = tmp / "prw5-aura.json"
        aura_path.write_text(
            json.dumps({"schema_version": 1, "source": "PRW5 Bound by Moonsilver", "cards": [BOUND_BY_MOONSILVER]}),
            encoding="utf-8",
        )
        db_path = tmp / "prw5.sqlite3"
        build_fixture_database(
            [
                aura_path,
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/activated-self-transform-cards.json",
            ],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition(
            "PRW5 Bound by Moonsilver",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [commander],
        )

    def test_prw5_bound_by_moonsilver_compile_wire_parity_and_fail_closed(self):
        record = self.db.lookup("Bound by Moonsilver", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)

        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile=PROFILE, trust_level="trusted",
        )
        self.assertGreaterEqual(len(programs), 1)
        for program in programs:
            bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile=PROFILE)
            self.assertTrue(bound["strict"], bound)

        # Existing attached-attack-block-prohibition-v1 omits cant_transform identically in Python & Rust.
        plain = DeclarationRestrictionTemplate(
            template_id="attached-attack-block-prohibition-v1",
            declarations=("attack", "block"),
            scope="attached",
        )
        plain_wire = plain.to_dict()
        self.assertNotIn("cant_transform", plain_wire)
        self.assertEqual(plain_wire, native.wire_declaration_restriction(plain))
        self.assertEqual(plain, DeclarationRestrictionTemplate.from_dict(plain_wire))

        # New attached-attack-block-transform-prohibition-v1 emits cant_transform=True identically in Python & Rust.
        moonsilver = DeclarationRestrictionTemplate(
            template_id="attached-attack-block-transform-prohibition-v1",
            declarations=("attack", "block"),
            scope="attached",
            cant_transform=True,
        )
        moonsilver_wire = moonsilver.to_dict()
        self.assertIs(moonsilver_wire.get("cant_transform"), True)
        self.assertEqual(moonsilver_wire, native.wire_declaration_restriction(moonsilver))
        self.assertEqual(moonsilver, DeclarationRestrictionTemplate.from_dict(moonsilver_wire))

        # Fail-closed constructor and wire validation.
        for bad_kwargs in (
            {"cant_transform": 1},
            {"cant_transform": False},
            {"template_id": "attached-attack-block-prohibition-v1", "cant_transform": True},
            {"scope": "self", "cant_transform": True},
            {"declarations": ("attack",), "cant_transform": True},
            {"subject": DeclarationObjectPredicate(types_any=("creature",)), "cant_transform": True},
            {"includes_planeswalkers": True, "cant_transform": True},
        ):
            kwargs = {
                "template_id": "attached-attack-block-transform-prohibition-v1",
                "declarations": ("attack", "block"),
                "scope": "attached",
                "cant_transform": True,
                **bad_kwargs,
            }
            with self.subTest(bad_kwargs=bad_kwargs), self.assertRaises(ValueError):
                DeclarationRestrictionTemplate(**kwargs)

        for bad_wire in (
            {**moonsilver_wire, "cant_transform": False},
            {**moonsilver_wire, "cant_transform": 1},
            {**plain_wire, "cant_transform": False},
        ):
            with self.subTest(bad_wire=bad_wire), self.assertRaises(ValueError):
                DeclarationRestrictionTemplate.from_dict(bad_wire)

    def test_prw5_bound_by_moonsilver_blocks_transform_and_resumes_when_removed(self):
        game = self.session(120055)
        engine = game.engine
        creature = self.add(engine, "Monica Rambeau // Photon, Living Light")
        aura = self.add(engine, "Bound by Moonsilver")
        aura.attached_to = creature.object_id

        # While attached and unphased, transform is blocked.
        self.assertIsNone(
            transform_permanent(engine, creature, expected_transform_count=0, day_night_instruction=False)
        )
        self.assertEqual(("Monica Rambeau", 0), (creature.active_face, creature.transform_count))

        # Attack and block declaration restrictions are also active for the attached creature.
        restrictions = engine._declaration_restrictions("attack", {creature.ref: ("B",)})[0]
        self.assertEqual((), restrictions.get(creature.ref, ()))
        block_restrictions = engine._declaration_restrictions("block", {creature.ref: ("other",)})[0]
        self.assertEqual((), block_restrictions.get(creature.ref, ()))

        # Replay preserves the attachment and transform prohibition.
        self.checkpoint(game)
        game = self.replay(game, load=True)
        engine = game.engine
        creature = game.state.cards[creature.object_id]
        aura = game.state.cards[aura.object_id]
        self.assertEqual(creature.object_id, aura.attached_to)
        self.assertIsNone(
            transform_permanent(engine, creature, expected_transform_count=0, day_night_instruction=False)
        )

        # Phasing out the Aura lifts the prohibition.
        aura.phased_out = True
        self.assertIsNotNone(
            transform_permanent(engine, creature, expected_transform_count=0, day_night_instruction=False)
        )
        self.assertEqual(("Photon, Living Light", 1), (creature.active_face, creature.transform_count))

        # Phasing back in re-applies the prohibition; detaching lifts it again.
        aura.phased_out = False
        self.assertIsNone(
            transform_permanent(engine, creature, expected_transform_count=1, day_night_instruction=False)
        )
        self.assertEqual(("Photon, Living Light", 1), (creature.active_face, creature.transform_count))

        aura.attached_to = None
        self.assertIsNotNone(
            transform_permanent(engine, creature, expected_transform_count=1, day_night_instruction=False)
        )
        self.assertEqual(("Monica Rambeau", 2), (creature.active_face, creature.transform_count))


class PaidAuraMoveTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Aura", [DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                                          DeckEntry("Plains", 99)], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_aura_controller_sacrifices_another_permanent_and_moves_only_once(self):
        from quorune.record import authoritative_state_hash

        game = self.session(861140)
        game.state.config.semantic_policy = "trusted_only"
        aura = self.add(game.engine, "Bound by Moonsilver", zone="hand", ref="aura")
        first = self.add(game.engine, "Grizzly Bears", seat="B", ref="first")
        second = self.add(game.engine, "Hill Giant", seat="C", ref="second")
        price = self.add(game.engine, "Ornithopter", ref="price")
        self.add(game.engine, "Plains", ref="spare")
        scenario.prepare_checkpoint(self, game, aura, mana={"C": 2, "W": 1})
        self.cast(game, "A", aura, [first.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(first.object_id, game.state.cards[aura.object_id].attached_to)
        self.priority(game, "A")
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (row for row in rows if row["id"].startswith("activate:aura:"))
        command = dict(action_id=action["id"], targets=[second.ref], cost_cards=[price.ref], pay="auto")

        def reject(actor, cmd):
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:" + actor, cmd).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))

        reject("B", command)
        reject("A", dict(command, cost_cards=[aura.ref]))
        reject("A", dict(command, cost_cards=[first.ref]))
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("graveyard", game.state.cards[price.object_id].zone)
        self.assertEqual(first.object_id, game.state.cards[aura.object_id].attached_to)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(second.object_id, game.state.cards[aura.object_id].attached_to)
        self.assertEqual("A", game.state.cards[aura.object_id].controller)
        self.priority(game, "A")
        reject("A", dict(command, targets=[first.ref], cost_cards=["spare"]))
        self.replay(game, load=True)

    def test_aura_move_requires_its_original_catalog_and_complete_cost(self):
        from copy import deepcopy
        from quorune.rules.attachment_action_capability_shapes import is_closed_sacrifice_aura_activation
        from server.deck_readiness import assess_deck

        programs = {}
        record = self.db.lookup("Bound by Moonsilver", fuzzy=False)
        report = assess_deck(self.db, DeckDefinition("Review", [DeckEntry(record.name)], []),
                             checked_card_programs=programs)
        self.assertTrue(report["card_rules_ready"])
        move, = (p for p in programs[record.oracle_id].abilities if p.event == "activate")
        self.assertTrue(is_closed_sacrifice_aura_activation(move))
        for mutation in ("price", "catalog", "target", "usage"):
            with self.subTest(mutation=mutation):
                altered = deepcopy(move)
                if mutation == "price":
                    altered.cost_schema["choices"] = []
                elif mutation == "catalog":
                    altered.handlers = []
                elif mutation == "target":
                    altered.target_schema["controller"] = "you"
                else:
                    altered.capability_dependencies.remove("activation.usage.once_per_turn")
                self.assertFalse(is_closed_sacrifice_aura_activation(altered))
