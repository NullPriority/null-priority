"""Focused unit and real-engine E2E tests for opening-hand entry Leylines.

Target cards:
- Leyline of Punishment (2608df54-dfbe-417d-aef5-49afbdfb03da) [already wired]
- Leyline of Lifeforce (997478aa-b790-4269-a626-abf0cb30fea0) [already wired]
- Leyline of Combustion (49a5c149-5067-4840-8385-c2989d7e5a34) [neutral template + hub patch pending]
- Leyline of Resonance (f69574dd-097f-4908-9cab-344b0eb39c62) [neutral template + hub patch pending]
- Leyline of Singularity (bc9f159b-984d-4b9f-8904-b38b5cb79636) [wired via continuous.characteristics.fixed-public-setting.v1, 0 new caps]
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from common import ROOT
from engine_advance_support import reset_session_checkpoint_and_logs
from mechanic_suite_support import (
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.leyline_opening_hand_enter_templates import (
    leyline_opening_hand_enter_node,
    leyline_opening_hand_enter_template,
    parse_leyline_opening_hand_enter_oracle,
    parse_leyline_opening_hand_line,
)
from quorune.continuous_effect_model import Layer
from quorune.deck import DeckDefinition, DeckEntry
from quorune.event_spell_copy_model import EVENT_SPELL_COPY_CAPABILITY
from quorune.model import CardInstance, GameConfig
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules import leyline_opening_hand_enter as owner
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_runtime.action_permissions import (
    OPENING_HAND_BATTLEFIELD_CAPABILITY,
    OPENING_HAND_BATTLEFIELD_HANDLER_ID,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


OPENING_LINE = "If this card is in your opening hand, you may begin the game with it on the battlefield."
DAMAGE_ORACLE = (
    f"{OPENING_LINE}\n"
    "Whenever you and/or at least one permanent you control becomes the target "
    "of a spell or ability an opponent controls, this enchantment deals 2 damage to that player."
)
LEGENDARY_ORACLE = (
    f"{OPENING_LINE}\n"
    "All nonland permanents are legendary."
)
SPELL_COPY_ORACLE = (
    f"{OPENING_LINE}\n"
    "Whenever you cast an instant or sorcery spell that targets only a single creature "
    "you control, copy that spell. You may choose new targets for the copy."
)


def _span(text: str) -> SourceSpan:
    return SourceSpan(start=0, end=len(text), line=1)


def _opening_legal_action(packet: dict, *, action_id: str) -> dict | None:
    found = find_legal_action(packet, action_id=action_id)
    if found is not None:
        return found
    decision = packet.get("decision") or {}
    for entry in decision.get("legal_actions") or ():
        if isinstance(entry, dict) and str(entry.get("id") or "") == action_id:
            return dict(entry)
    return None


class LeylineOpeningHandEnterUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_leyline_opening_hand_enter_parses_opening_hand_line(self) -> None:
        self.assertTrue(parse_leyline_opening_hand_line(OPENING_LINE))
        self.assertTrue(
            parse_leyline_opening_hand_line(
                "If Synthetic Seal is in your opening hand, you may begin the game with it on the battlefield.",
                source_name="Synthetic Seal",
            )
        )
        self.assertFalse(
            parse_leyline_opening_hand_line(
                "If this card is in your opening hand and you're not the starting player, "
                "you may begin the game with it on the battlefield."
            )
        )

    def test_leyline_opening_hand_enter_parses_all_three_residual_variants(self) -> None:
        dmg = parse_leyline_opening_hand_enter_oracle(DAMAGE_ORACLE, printed_types=("enchantment",))
        self.assertIsNotNone(dmg)
        assert dmg is not None
        self.assertEqual(dmg.kind, owner.LeylineOpeningHandKind.PROTECTED_TARGET_DAMAGE)
        self.assertEqual(dmg.damage_amount, 2)

        leg = parse_leyline_opening_hand_enter_oracle(LEGENDARY_ORACLE, printed_types=("enchantment",))
        self.assertIsNotNone(leg)
        assert leg is not None
        self.assertEqual(leg.kind, owner.LeylineOpeningHandKind.NONLAND_LEGENDARY_STATIC)

        copy_spec = parse_leyline_opening_hand_enter_oracle(SPELL_COPY_ORACLE, printed_types=("enchantment",))
        self.assertIsNotNone(copy_spec)
        assert copy_spec is not None
        self.assertEqual(copy_spec.kind, owner.LeylineOpeningHandKind.SINGLE_CREATURE_SPELL_COPY)
        self.assertEqual(copy_spec.spell_types, ("instant", "sorcery"))
        self.assertTrue(copy_spec.retarget)

    def test_leyline_opening_hand_enter_template_uses_canonical_damage_and_copy_ops(self) -> None:
        dmg_compiled = leyline_opening_hand_enter_template(DAMAGE_ORACLE)
        self.assertIsNotNone(dmg_compiled)
        assert dmg_compiled is not None
        self.assertEqual(dmg_compiled[0], owner.PROTECTED_TARGET_DAMAGE_TEMPLATE)
        self.assertEqual(
            dmg_compiled[1][0],
            {
                "op": "damage",
                "source": "$source",
                "target": "$context.stack_controller",
                "amount": 2,
            },
        )
        self.assertEqual(dmg_compiled[2][0]["handler_id"], OPENING_HAND_BATTLEFIELD_HANDLER_ID)

        leg_compiled = leyline_opening_hand_enter_template(LEGENDARY_ORACLE)
        self.assertIsNotNone(leg_compiled)
        assert leg_compiled is not None
        self.assertEqual(leg_compiled[0], owner.NONLAND_LEGENDARY_STATIC_TEMPLATE)
        self.assertEqual(leg_compiled[2][0]["handler_id"], OPENING_HAND_BATTLEFIELD_HANDLER_ID)
        self.assertEqual(leg_compiled[2][1]["schema_version"], 1)
        self.assertEqual(leg_compiled[2][1]["event"], "characteristics.evaluate")
        self.assertEqual(leg_compiled[2][1]["add_supertypes"], ["Legendary"])

        copy_compiled = leyline_opening_hand_enter_template(SPELL_COPY_ORACLE)
        self.assertIsNotNone(copy_compiled)
        assert copy_compiled is not None
        self.assertEqual(copy_compiled[0], owner.SINGLE_CREATURE_SPELL_COPY_TEMPLATE)
        self.assertEqual(copy_compiled[1][0]["op"], "copy_stack_item")
        self.assertNotIn("retain_targets_only", copy_compiled[1][0])

        self.assertIn(OPENING_HAND_BATTLEFIELD_CAPABILITY, owner.PROTECTED_TARGET_DAMAGE_DEPENDENCIES)
        self.assertIn(OPENING_HAND_BATTLEFIELD_CAPABILITY, owner.NONLAND_LEGENDARY_STATIC_DEPENDENCIES)
        self.assertIn(owner.NONLAND_LEGENDARY_STATIC_CAPABILITY, owner.NONLAND_LEGENDARY_STATIC_DEPENDENCIES)
        self.assertIn(OPENING_HAND_BATTLEFIELD_CAPABILITY, owner.SINGLE_CREATURE_SPELL_COPY_DEPENDENCIES)
        self.assertIn(EVENT_SPELL_COPY_CAPABILITY, owner.SINGLE_CREATURE_SPELL_COPY_DEPENDENCIES)
        for cap in owner.TRUSTED_REUSED_DEPENDENCIES:
            entry = self.registry.capability(cap)
            self.assertIsNotNone(entry, f"Missing capability: {cap}")
            self.assertEqual(entry["status"], "trusted")

    def test_leyline_opening_hand_enter_fails_closed_on_invalid_shapes(self) -> None:
        self.assertIsNone(parse_leyline_opening_hand_enter_oracle("All nonland permanents are legendary."))
        self.assertIsNone(parse_leyline_opening_hand_enter_oracle(f"{LEGENDARY_ORACLE}\nDraw a card."))
        self.assertIsNone(parse_leyline_opening_hand_enter_oracle(LEGENDARY_ORACLE, printed_types=("instant",)))
        self.assertIsNone(
            parse_leyline_opening_hand_enter_oracle(
                f"{OPENING_LINE}\n"
                "Whenever you and/or at least one permanent you control becomes the target "
                "of a spell or ability an opponent controls, this enchantment deals 0 damage to that player."
            )
        )
        with self.assertRaises(ValueError):
            owner.LeylineOpeningHandSpec.from_dict(
                {"schema_version": 1, "kind": "unknown_variant", "damage_amount": None, "spell_types": [], "retarget": False}
            )
        with self.assertRaises(ValueError):
            owner.LeylineOpeningHandSpec.from_dict(
                {"schema_version": 1, "kind": "protected_target_damage", "damage_amount": -1, "spell_types": [], "retarget": False}
            )

    def test_leyline_opening_hand_enter_spec_round_trip(self) -> None:
        for oracle in (DAMAGE_ORACLE, LEGENDARY_ORACLE, SPELL_COPY_ORACLE):
            spec = parse_leyline_opening_hand_enter_oracle(oracle, printed_types=("enchantment",))
            self.assertIsNotNone(spec)
            assert spec is not None
            self.assertEqual(owner.LeylineOpeningHandSpec.from_dict(spec.to_dict()), spec)

    def test_leyline_opening_hand_enter_pure_helpers_and_layer4_handler(self) -> None:
        self.assertEqual(owner.is_nonland_permanent_made_legendary(("creature",), ()), ("legendary",))
        self.assertEqual(owner.is_nonland_permanent_made_legendary(("land",), ()), ())
        self.assertEqual(owner.is_nonland_permanent_made_legendary(("enchantment",), ("legendary",)), ("legendary",))

        handler = owner.NonlandLegendaryStaticHandler()
        desc = owner.nonland_legendary_static_descriptor()
        ctx = SimpleNamespace(source_object_id="obj:leyline", component_id="c1", source_timestamp=7)
        effects = handler.lower(desc, ctx)
        self.assertEqual(len(effects), 1)
        eff = effects[0]
        self.assertEqual(eff.layer, Layer.TYPE)
        self.assertEqual(eff.sublayer, "4")
        self.assertEqual(eff.operations[0].field, "supertypes")
        self.assertEqual(tuple(eff.operations[0].value), ("Legendary",))
        self.assertEqual(eff.applies.zones, ("battlefield",))
        self.assertEqual(eff.applies.excluded_types, ("land",))
        with self.assertRaises(SemanticNodeError):
            handler.validate({**desc, "scope": "all_permanents"})

        self.assertTrue(
            owner.spell_targets_single_controlled_creature(
                "A",
                [{"ref": "obj:1", "kind": "permanent", "controller": "A", "types": ("creature",)}],
            )
        )
        self.assertTrue(
            owner.spell_targets_single_controlled_creature(
                "A",
                [
                    {"ref": "obj:1", "kind": "permanent", "controller": "A", "types": ("creature",)},
                    {"ref": "obj:1", "kind": "permanent", "controller": "A", "types": ("creature",)},
                ],
            )
        )
        self.assertFalse(
            owner.spell_targets_single_controlled_creature(
                "A",
                [
                    {"ref": "obj:1", "kind": "permanent", "controller": "A", "types": ("creature",)},
                    {"ref": "obj:2", "kind": "permanent", "controller": "A", "types": ("creature",)},
                ],
            )
        )
        self.assertFalse(
            owner.spell_targets_single_controlled_creature(
                "A",
                [{"ref": "obj:2", "kind": "permanent", "controller": "B", "types": ("creature",)}],
            )
        )
        self.assertFalse(owner.spell_targets_single_controlled_creature("A", []))

    def test_leyline_opening_hand_enter_dependency_gate_fails_closed_for_unregistered_cap(self) -> None:
        node = leyline_opening_hand_enter_node(
            node_id="n1",
            line=DAMAGE_ORACLE,
            span=_span(DAMAGE_ORACLE),
            printed_types=("enchantment",),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertIsNotNone(node)
        assert node is not None
        self.assertEqual(
            owner.leyline_opening_hand_program_dependencies(node),
            owner.PROTECTED_TARGET_DAMAGE_DEPENDENCIES,
        )

        # Layer-4 supertype addition capability is not yet registered in default registry -> fails closed.
        residuals: list[str] = []
        blocked = leyline_opening_hand_enter_node(
            node_id="n2",
            line=LEGENDARY_ORACLE,
            span=_span(LEGENDARY_ORACLE),
            printed_types=("enchantment",),
            capability_registry=self.registry,
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertIsNone(blocked)
        self.assertEqual(residuals, [f"n2:{owner.NONLAND_LEGENDARY_STATIC_TEMPLATE}:blocked"])

        # Real CapabilityRegistry with opening-hand capability blocked also fails closed.
        raw_doc = self.registry.to_dict() if hasattr(self.registry, "to_dict") else None
        if raw_doc is not None:
            blocked_caps = [
                {**entry, "status": "blocked"} if entry.get("id") == OPENING_HAND_BATTLEFIELD_CAPABILITY else entry
                for entry in raw_doc["capabilities"]
            ]
            blocked_reg = CapabilityRegistry({**raw_doc, "capabilities": blocked_caps})
            copy_residuals: list[str] = []
            copy_blocked = leyline_opening_hand_enter_node(
                node_id="n3",
                line=SPELL_COPY_ORACLE,
                span=_span(SPELL_COPY_ORACLE),
                printed_types=("enchantment",),
                capability_registry=blocked_reg,
                capability_profile="commander_review",
                residuals=copy_residuals,
            )
            self.assertIsNone(copy_blocked)
            self.assertEqual(copy_residuals, [f"n3:{owner.SINGLE_CREATURE_SPELL_COPY_TEMPLATE}:blocked"])


class LeylineOpeningHandEnterE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp = tempfile.TemporaryDirectory()
        singularity_fixture = Path(cls.temp.name) / "leyline-singularity-cards.json"
        singularity_fixture.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "fixture_kind": "leyline_singularity_pinned_records",
                    "source": "Pinned catalog records and official rulings for Leyline of Singularity tests.",
                    "cards": [
                        {
                            "oracle_id": "bc9f159b-984d-4b9f-8904-b38b5cb79636",
                            "name": "Leyline of Singularity",
                            "mana_cost": "{2}{U}{U}",
                            "cmc": 4.0,
                            "type_line": "Enchantment",
                            "oracle_text": (
                                "If this card is in your opening hand, you may begin the game with it on the battlefield.\n"
                                "All nonland permanents are legendary."
                            ),
                            "power": None,
                            "toughness": None,
                            "loyalty": None,
                            "defense": None,
                            "colors": ["U"],
                            "color_identity": ["U"],
                            "keywords": [],
                            "produced_mana": [],
                            "layout": "normal",
                            "released_at": "2006-02-03",
                            "legalities": {
                                "alchemy": "not_legal",
                                "brawl": "not_legal",
                                "commander": "legal",
                                "competitivebrawl": "not_legal",
                                "duel": "legal",
                                "future": "not_legal",
                                "gladiator": "not_legal",
                                "historic": "not_legal",
                                "legacy": "legal",
                                "modern": "legal",
                                "oathbreaker": "legal",
                                "oldschool": "not_legal",
                                "pauper": "not_legal",
                                "paupercommander": "not_legal",
                                "penny": "legal",
                                "pioneer": "not_legal",
                                "predh": "legal",
                                "premodern": "not_legal",
                                "standard": "not_legal",
                                "standardbrawl": "not_legal",
                                "timeless": "not_legal",
                                "tlr": "not_legal",
                                "vintage": "legal",
                            },
                        },
                        {
                            "oracle_id": "2fcc69ff-8ab5-4e14-afe3-db892049a872",
                            "name": "Boreal Druid",
                            "mana_cost": "{G}",
                            "cmc": 1.0,
                            "type_line": "Snow Creature \u2014 Elf Druid",
                            "oracle_text": "{T}: Add {C}.",
                            "power": "1",
                            "toughness": "1",
                            "loyalty": None,
                            "defense": None,
                            "colors": ["G"],
                            "color_identity": ["G"],
                            "keywords": [],
                            "produced_mana": ["C"],
                            "layout": "normal",
                            "released_at": "2006-07-21",
                            "legalities": {
                                "alchemy": "not_legal",
                                "brawl": "not_legal",
                                "commander": "legal",
                                "competitivebrawl": "not_legal",
                                "duel": "legal",
                                "future": "not_legal",
                                "gladiator": "not_legal",
                                "historic": "not_legal",
                                "legacy": "legal",
                                "modern": "legal",
                                "oathbreaker": "legal",
                                "oldschool": "not_legal",
                                "pauper": "legal",
                                "paupercommander": "legal",
                                "penny": "not_legal",
                                "pioneer": "not_legal",
                                "predh": "legal",
                                "premodern": "not_legal",
                                "standard": "not_legal",
                                "standardbrawl": "not_legal",
                                "timeless": "not_legal",
                                "tlr": "legal",
                                "vintage": "legal",
                            },
                        },
                    ],
                    "rulings": [
                        {
                            "oracle_id": "bc9f159b-984d-4b9f-8904-b38b5cb79636",
                            "published_at": "2006-02-01",
                            "source": "wotc",
                            "comment": "Adding a supertype doesn't overwrite other supertypes. Each nonland permanent will be legendary in addition to its other supertypes.",
                        },
                        {
                            "oracle_id": "bc9f159b-984d-4b9f-8904-b38b5cb79636",
                            "published_at": "2013-07-01",
                            "source": "wotc",
                            "comment": "If the game starts with more than one Leyline of Singularity under a single player's control, all but one of them will be put into their owners' graveyards right after the upkeep of the first turn starts. If the game started with multiple copies of any other Leylines under a single player's control, that player will also put all but one of them into their graveyard at that time.",
                        },
                        {
                            "oracle_id": "bc9f159b-984d-4b9f-8904-b38b5cb79636",
                            "published_at": "2013-07-01",
                            "source": "wotc",
                            "comment": "The \"legend rule\" says that if a player controls two or more legendary permanents with the same name, that player chooses one of them and the rest are put into their owners' graveyards. Notably, if you control Leyline of Singularity and two or more creature tokens with the same name, only one of the tokens will be allowed to remain on the battlefield.",
                        },
                        {
                            "oracle_id": "bc9f159b-984d-4b9f-8904-b38b5cb79636",
                            "published_at": "2021-03-19",
                            "source": "wotc",
                            "comment": "A player's \"opening hand\" is the hand of cards the player has after all players have taken mulligans. If players have any cards in hand that allow actions to be taken with them from a player's opening hand, the starting player takes all such actions first in any order, followed by each other player in turn order. Then the first turn begins.",
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
        db_path = Path(cls.temp.name) / "leyline-opening-hand.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/opening-hand-battlefield-cards.json",
                ROOT / "tests/fixtures/unpreventable-damage-cards.json",
                ROOT / "tests/fixtures/event-player-fixed-damage-cards.json",
                ROOT / "tests/fixtures/event-spell-copy-cards.json",
                ROOT / "tests/fixtures/mandatory-single-stack-target-change-cards.json",
                singularity_fixture,
            ],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute="temp")

    def checkpoint(self, session: CommanderSession) -> None:
        reset_session_checkpoint_and_logs(session, session.state, checkpoint_envelope)

    def replay(self, session: CommanderSession, *, load: bool = True) -> CommanderSession:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "leyline-opening-hand"
            session.save(path)
            result = replay_record(path, self.db, verify=True)
            self.assertTrue(result["ok"], result)
            self.assertEqual(authoritative_state_hash(session.state), result["final_state_hash"])
            if load:
                resumed = CommanderSession.load(self.db, path)
                self.assertEqual(
                    authoritative_state_hash(session.state),
                    authoritative_state_hash(resumed.state),
                )
                return resumed
            return session

    def _opening_session(self, seed: int, opening_cards: dict[str, list[str]]) -> CommanderSession:
        decks: dict[str, DeckDefinition] = {}
        for seat in "ABCD":
            names = opening_cards.get(seat, [])
            decks[seat] = DeckDefinition(
                f"Leyline E2E {seat}",
                [DeckEntry("Generic Bound Commander", 1, "commander")]
                + ([DeckEntry("Generic Bound Plains", 7 - len(names))] if len(names) < 7 else [])
                + [DeckEntry(name, 1) for name in names],
                ["Generic Bound Commander"],
            )
        session = CommanderSession.create(
            self.db,
            decks,
            first_player="A",
            seed=seed,
            config=GameConfig(seed=seed, auto_pass_empty_priority=False),
        )
        # Ensure every seat has private library cards so turn-1 draw step never decks out seat A.
        for seat in "ABCD":
            for idx in range(3):
                spare = CardInstance(
                    object_id=f"fixture:opening-spare-{seat}-{idx}",
                    ref=f"opening-spare-{seat}-{idx}",
                    oracle_id=self.db.lookup("Generic Bound Plains").oracle_id,
                    printed_name="Generic Bound Plains",
                    owner=seat,
                    controller=seat,
                    zone="library",
                    zone_timestamp=session.engine._next_zone_timestamp(),
                    known_to=[],
                    revealed_to=[],
                )
                session.engine.state.cards[spare.object_id] = spare
                session.engine.state.players[seat].zones["library"].append(spare.object_id)
        self.checkpoint(session)
        return session

    def _keep_all(self, session: CommanderSession) -> None:
        for seat in session.state.turn_order:
            packet = session.packet(f"pilot:{seat}", full=True)
            keep_action = _opening_legal_action(packet, action_id="keep")
            self.assertIsNotNone(keep_action, f"Missing keep legal action for seat {seat}")
            result = session.act(f"pilot:{seat}", {"action_id": "keep"})
            self.assertTrue(result.ok, result.summary)

    def _hand_card(self, session: CommanderSession, name: str, seat: str = "A"):
        return next(
            session.state.cards[oid]
            for oid in session.state.players[seat].zones["hand"]
            if session.state.cards[oid].printed_name == name
        )

    def _add_catalog_card(
        self,
        session: CommanderSession,
        name: str,
        *,
        seat: str = "A",
        zone: str = "battlefield",
        ref: str | None = None,
    ) -> CardInstance:
        engine = session.engine
        row = require_catalog_card(self, self.db, name)
        if not engine.semantics.programs_for_oracle(row.oracle_id):
            register_generated_programs(
                self.db,
                engine.semantics,
                (row,),
                trust_level="provisional",
                capability_registry=self.registry,
                capability_profile="commander_review",
                promote_exact_runtime_handlers=True,
                promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True,
                promote_exact_capability_declarations=True,
            )
        key = ref or f"{seat.lower()}-{name.lower().replace(' ', '-')}"
        card = CardInstance(
            object_id=f"fixture:{key}",
            ref=key,
            oracle_id=row.oracle_id,
            printed_name=row.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats) if zone == "battlefield" else [seat],
            revealed_to=list(engine.seats) if zone == "battlefield" else [seat],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def _advance_to_main(self, session: CommanderSession) -> None:
        for _ in range(24):
            if session.state.phase == "precombat_main" and session.state.step == "main":
                return
            principals = session.pending_principals()
            if not principals:
                break
            res = session.act(principals[0], {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.assertEqual((session.state.phase, session.state.step), ("precombat_main", "main"))

    def _pass_priority_to(self, session: CommanderSession, target_seat: str) -> None:
        for _ in range(12):
            if session.state.priority_player == target_seat:
                return
            principals = session.pending_principals()
            self.assertTrue(principals)
            res = session.act(principals[0], {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.assertEqual(session.state.priority_player, target_seat)

    def _resolve_top(self, session: CommanderSession) -> None:
        start_depth = len(session.state.stack)
        self.assertGreater(start_depth, 0)
        for _ in range(12):
            if len(session.state.stack) < start_depth:
                return
            principals = session.pending_principals()
            self.assertTrue(principals)
            res = session.act(principals[0], {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.fail("Top stack item did not resolve")

    def _resolve_all(self, session: CommanderSession) -> None:
        for _ in range(32):
            if not session.state.stack:
                return
            principals = session.pending_principals()
            self.assertTrue(principals)
            res = session.act(principals[0], {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.fail("Stack did not empty")

    def test_leyline_opening_hand_enter_punishment_e2e_catalog_action(self) -> None:
        rec = require_catalog_card(self, self.db, "Leyline of Punishment")
        self.assertEqual(rec.oracle_id, "2608df54-dfbe-417d-aef5-49afbdfb03da")
        sentinel = make_unique_sentinel("leyline-opening-hand-enter", "punishment")
        session = self._opening_session(84301101, {"A": ["Leyline of Punishment"]})
        card = self._hand_card(session, "Leyline of Punishment", "A")
        card.ref = sentinel
        self._keep_all(session)

        # Timing / priority window: pre-game opening.hand before turn 1 starts.
        self.assertFalse(session.state.started)
        self.assertIsNone(session.state.current_turn)
        self.assertIsNone(session.state.priority_player)
        self.assertEqual(session.state.pending_decision.kind, "opening.hand")
        self.assertEqual(list(session.state.pending_decision.actors), ["A"])

        # Privacy: unique sentinel hidden from every opponent packet.
        assert_sentinel_hidden(self, session, sentinel, ("pilot:B", "pilot:C", "pilot:D"))

        # Negative controls: wrong seat and unknown/duplicate refs leave hash unchanged.
        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act("pilot:B", {"action_id": "choose", "choices": {"refs": [sentinel]}}),
        )
        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act("pilot:A", {"action_id": "choose", "choices": {"refs": [sentinel, sentinel]}}),
        )
        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act("pilot:A", {"action_id": "choose", "choices": {"refs": ["unknown-ref"]}}),
        )

        # Traverse unmodified legal action offer -> session.act(...).
        packet_a = session.packet("pilot:A", full=True)
        choose_action = _opening_legal_action(packet_a, action_id="choose")
        self.assertIsNotNone(choose_action)
        result = session.act("pilot:A", {"action_id": "choose", "choices": {"refs": [sentinel]}})
        self.assertTrue(result.ok, result.summary)

        # Result + replay(load=True) hash match.
        self.assertEqual(session.state.cards[card.object_id].zone, "battlefield")
        self.assertTrue(session.state.started)
        self.assertEqual(session.state.turn_sequence, 1)
        self.assertEqual((session.state.active_player, session.state.step), ("A", "upkeep"))
        self.assertFalse(session.state.stack)
        assert_replay_hash_match(self, self, session)

    def test_leyline_opening_hand_enter_lifeforce_e2e_catalog_action(self) -> None:
        rec = require_catalog_card(self, self.db, "Leyline of Lifeforce")
        self.assertEqual(rec.oracle_id, "997478aa-b790-4269-a626-abf0cb30fea0")
        sentinel = make_unique_sentinel("leyline-opening-hand-enter", "lifeforce")
        session = self._opening_session(84301102, {"A": ["Leyline of Lifeforce"]})
        card = self._hand_card(session, "Leyline of Lifeforce", "A")
        card.ref = sentinel
        self._keep_all(session)

        self.assertFalse(session.state.started)
        self.assertEqual(session.state.pending_decision.kind, "opening.hand")
        assert_sentinel_hidden(self, session, sentinel, ("pilot:B", "pilot:C", "pilot:D"))

        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act("pilot:C", {"action_id": "choose", "choices": {"refs": [sentinel]}}),
        )

        packet_a = session.packet("pilot:A", full=True)
        choose_action = _opening_legal_action(packet_a, action_id="choose")
        self.assertIsNotNone(choose_action)
        result = session.act("pilot:A", {"action_id": "choose", "choices": {"refs": [sentinel]}})
        self.assertTrue(result.ok, result.summary)

        self.assertEqual(session.state.cards[card.object_id].zone, "battlefield")
        self.assertTrue(session.state.started)
        self.assertEqual(session.state.turn_sequence, 1)
        self.assertFalse(session.state.stack)
        assert_replay_hash_match(self, self, session)

    def test_leyline_opening_hand_enter_combustion_e2e_catalog_action(self) -> None:
        combustion = require_catalog_card(self, self.db, "Leyline of Combustion")
        self.assertEqual(combustion.oracle_id, "49a5c149-5067-4840-8385-c2989d7e5a34")
        c_ir = compile_oracle_card(
            combustion,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(c_ir.status, "exact", c_ir.material_residuals)

        sentinel = make_unique_sentinel("leyline-opening-hand-enter", "combustion")
        session = self._opening_session(84301103, {"A": ["Leyline of Combustion"]})
        card = self._hand_card(session, "Leyline of Combustion", "A")
        card.ref = sentinel
        self._keep_all(session)

        # Pre-turn-1 opening.hand window + privacy + negative rollback.
        self.assertFalse(session.state.started)
        self.assertEqual(session.state.pending_decision.kind, "opening.hand")
        self.assertEqual(list(session.state.pending_decision.actors), ["A"])
        assert_sentinel_hidden(self, session, sentinel, ("pilot:B", "pilot:C", "pilot:D"))
        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act("pilot:B", {"action_id": "choose", "choices": {"refs": [sentinel]}}),
        )
        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act("pilot:A", {"action_id": "choose", "choices": {"refs": [sentinel, sentinel]}}),
        )

        # Traverse unmodified legal action -> battlefield before turn 1.
        packet_a = session.packet("pilot:A", full=True)
        choose_action = _opening_legal_action(packet_a, action_id="choose")
        self.assertIsNotNone(choose_action)
        res = session.act("pilot:A", {"action_id": "choose", "choices": {"refs": [sentinel]}})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(session.state.cards[card.object_id].zone, "battlefield")
        self.assertEqual(session.state.turn_sequence, 1)
        assert_replay_hash_match(self, self, session)

        # Advance to main phase; stage Bolt (B), Counterspell (A), hidden privacy sentinel (C).
        self._advance_to_main(session)
        bolt = self._add_catalog_card(session, "Lightning Bolt", seat="B", zone="hand", ref="loc-bolt-b")
        counter = self._add_catalog_card(session, "Counterspell", seat="A", zone="hand", ref="loc-counter-a")
        hidden_c = self._add_catalog_card(session, "Grizzly Bears", seat="C", zone="hand", ref="sentinel-loc-c-hand-9a7f3c2e")
        hidden_c.known_to = ["C"]
        session.state.players["B"].mana_pool["R"] = 1
        session.state.players["A"].mana_pool["U"] = 2
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine._grant_priority("B")
        session.engine.pump()

        # 2019-07-12 ruling: trigger goes on stack above Lightning Bolt and resolves even if Bolt is countered.
        b_packet = session.packet("pilot:B", full=True)
        bolt_offer = find_legal_action(b_packet, action_id=f"cast:{bolt.ref}")
        self.assertIsNotNone(bolt_offer, f"Missing legal cast offer for Lightning Bolt: {b_packet['decision']}")
        cast_res = session.act("pilot:B", {"action_id": f"cast:{bolt.ref}", "targets": ["A"], "pay": "auto"})
        self.assertTrue(cast_res.ok, cast_res.summary)
        self.assertEqual(len(session.state.stack), 2, f"Expected [Lightning Bolt, Leyline trigger], got {session.state.stack}")
        bolt_item, trig_item = session.state.stack[0], session.state.stack[1]
        self.assertEqual(bolt_item.card_object_id, bolt.object_id)
        self.assertEqual(trig_item.kind, "triggered_ability")
        self.assertEqual(trig_item.source_object_id, card.object_id)
        assert_sentinel_hidden(self, session, hidden_c.ref, ("pilot:A", "pilot:B", "pilot:D"))

        # Let Leyline trigger resolve first (before Lightning Bolt), then counter Lightning Bolt.
        self._resolve_top(session)
        self.assertEqual(session.state.players["B"].life, 38)
        self.assertEqual(session.state.players["A"].life, 40)
        self.assertEqual(len(session.state.stack), 1)

        self._pass_priority_to(session, "A")
        a_packet = session.packet("pilot:A", full=True)
        counter_offer = find_legal_action(a_packet, action_id=f"cast:{counter.ref}")
        self.assertIsNotNone(counter_offer)
        c_res = session.act("pilot:A", {"action_id": f"cast:{counter.ref}", "targets": [bolt_item.ref], "pay": "auto"})
        self.assertTrue(c_res.ok, c_res.summary)
        self._resolve_all(session)
        # Bolt was countered: A still at 40, B took 2 from Leyline of Combustion!
        self.assertEqual(session.state.players["A"].life, 40)
        self.assertEqual(session.state.players["B"].life, 38)
        assert_replay_hash_match(self, self, session)

    def test_leyline_opening_hand_enter_combustion_multi_target_triggers_once(self) -> None:
        session = self._opening_session(84301104, {"A": ["Leyline of Combustion"]})
        card = self._hand_card(session, "Leyline of Combustion", "A")
        self._keep_all(session)
        res = session.act("pilot:A", {"action_id": "choose", "choices": {"refs": [card.ref]}})
        self.assertTrue(res.ok, res.summary)
        self._advance_to_main(session)

        bears = self._add_catalog_card(session, "Grizzly Bears", seat="A", zone="battlefield", ref="loc-bears-a")
        twin_bolt = self._add_catalog_card(session, "Twin Bolt", seat="B", zone="hand", ref="loc-twin-bolt-b")
        session.state.players["B"].mana_pool.update({"R": 1, "C": 1})
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine._grant_priority("B")
        session.engine.pump()

        b_packet = session.packet("pilot:B", full=True)
        twin_offer = find_legal_action(b_packet, action_id=f"cast:{twin_bolt.ref}")
        self.assertIsNotNone(twin_offer, f"Missing legal cast offer for Twin Bolt: {b_packet['decision']}")
        cast_res = session.act(
            "pilot:B",
            {
                "action_id": f"cast:{twin_bolt.ref}",
                "targets": ["A", bears.ref],
                "damage_allocation": {"A": 1, bears.ref: 1},
                "pay": "auto",
            },
        )
        self.assertTrue(cast_res.ok, cast_res.summary)
        triggers = [
            item for item in session.state.stack
            if item.kind == "triggered_ability" and item.source_object_id == card.object_id
        ]
        # 2019-07-12 ruling: spell targeting both you AND a permanent you control triggers Leyline of Combustion ONCE.
        self.assertEqual(len(triggers), 1, f"Expected 1 trigger for multi-target spell, got {len(triggers)}: {triggers}")
        self._resolve_all(session)
        self.assertEqual(session.state.players["B"].life, 38)
        assert_replay_hash_match(self, self, session)

    def test_leyline_opening_hand_enter_resonance_e2e_catalog_action(self) -> None:
        resonance = require_catalog_card(self, self.db, "Leyline of Resonance")
        self.assertEqual(resonance.oracle_id, "f69574dd-097f-4908-9cab-344b0eb39c62")
        r_ir = compile_oracle_card(
            resonance,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(r_ir.status, "exact", r_ir.material_residuals)

        sentinel = make_unique_sentinel("leyline-opening-hand-enter", "resonance")
        session = self._opening_session(84301120, {"A": ["Leyline of Resonance"]})
        card = self._hand_card(session, "Leyline of Resonance", "A")
        card.ref = sentinel
        self._keep_all(session)

        # Pre-turn-1 opening.hand window + privacy + negative rollback.
        self.assertFalse(session.state.started)
        self.assertEqual(session.state.pending_decision.kind, "opening.hand")
        self.assertEqual(list(session.state.pending_decision.actors), ["A"])
        assert_sentinel_hidden(self, session, sentinel, ("pilot:B", "pilot:C", "pilot:D"))
        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act("pilot:B", {"action_id": "choose", "choices": {"refs": [sentinel]}}),
        )
        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act("pilot:A", {"action_id": "choose", "choices": {"refs": [sentinel, sentinel]}}),
        )

        # Traverse unmodified legal action -> battlefield before turn 1.
        packet_a = session.packet("pilot:A", full=True)
        choose_action = _opening_legal_action(packet_a, action_id="choose")
        self.assertIsNotNone(choose_action)
        res = session.act("pilot:A", {"action_id": "choose", "choices": {"refs": [sentinel]}})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(session.state.cards[card.object_id].zone, "battlefield")
        self.assertEqual(session.state.turn_sequence, 1)
        assert_replay_hash_match(self, self, session)

        # Stage two controlled creatures (g1, g2), opponent creature (b_bears), spells, and seat C sentinel.
        self._advance_to_main(session)
        g1 = self._add_catalog_card(session, "Grizzly Bears", seat="A", zone="battlefield", ref="lor-bears-a1")
        g2 = self._add_catalog_card(session, "Grizzly Bears", seat="A", zone="battlefield", ref="lor-bears-a2")
        b_bears = self._add_catalog_card(session, "Grizzly Bears", seat="B", zone="battlefield", ref="lor-bears-b1")
        gg1 = self._add_catalog_card(session, "Giant Growth", seat="A", zone="hand", ref="lor-gg-a1")
        gg2 = self._add_catalog_card(session, "Giant Growth", seat="A", zone="hand", ref="lor-gg-a2")
        bolt = self._add_catalog_card(session, "Lightning Bolt", seat="A", zone="hand", ref="lor-bolt-a1")
        twin = self._add_catalog_card(session, "Twin Bolt", seat="A", zone="hand", ref="lor-twin-a1")
        hidden_c = self._add_catalog_card(session, "Grizzly Bears", seat="C", zone="hand", ref="sentinel-lor-c-hand-9a7f3c2e")
        hidden_c.known_to = ["C"]
        session.state.players["A"].mana_pool.update({"G": 2, "R": 2, "C": 1})
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine._grant_priority("A")
        session.engine.pump()

        # Positive: cast Giant Growth targeting single controlled creature g1 -> triggers copy, retarget to g2!
        a_packet = session.packet("pilot:A", full=True)
        self.assertIsNotNone(find_legal_action(a_packet, action_id=f"cast:{gg1.ref}"))
        cast_res = session.act("pilot:A", {"action_id": f"cast:{gg1.ref}", "targets": [g1.ref], "pay": "auto"})
        self.assertTrue(cast_res.ok, cast_res.summary)
        self.assertEqual(len(session.state.stack), 2)
        self.assertEqual(session.state.stack[1].kind, "triggered_ability")
        self.assertEqual(session.state.stack[1].source_object_id, card.object_id)
        assert_sentinel_hidden(self, session, hidden_c.ref, ("pilot:A", "pilot:B", "pilot:D"))

        for _ in range(8):
            if session.state.pending_decision and session.state.pending_decision.kind != "priority":
                break
            p_res = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(p_res.ok, p_res.summary)
        self.assertEqual(session.state.pending_decision.kind, "semantic.choice")
        choice_payload = session.state.pending_decision.payload_by_actor["A"]
        self.assertEqual(choice_payload["operation"], "copy_stack_item")
        # Retarget copy to g2; illegal wrong-seat choice leaves hash unchanged.
        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act("pilot:B", {"action_id": "choose", "targets": [g2.ref]}),
        )
        choose_res = session.act("pilot:A", {"action_id": "choose", "targets": [g2.ref]})
        self.assertTrue(choose_res.ok, choose_res.summary)
        self.assertEqual(len(session.state.stack), 2)
        self.assertEqual(session.state.stack[1].kind, "spell_copy")
        self.assertEqual(list(session.state.stack[1].targets), [g2.ref])
        self._resolve_all(session)
        # Both g1 (original) and g2 (retargeted copy) got +3/+3 -> 5/5!
        for creature in (g1, g2):
            eff = session.engine._effective_card_data(creature)
            self.assertEqual((int(eff["power"]), int(eff["toughness"])), (5, 5))
        assert_replay_hash_match(self, self, session)

        # Negative control 1: spell targeting opponent's creature does NOT trigger Leyline of Resonance.
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine._grant_priority("A")
        session.engine.pump()
        neg1 = session.act("pilot:A", {"action_id": f"cast:{gg2.ref}", "targets": [b_bears.ref], "pay": "auto"})
        self.assertTrue(neg1.ok, neg1.summary)
        self.assertEqual(len(session.state.stack), 1)
        self.assertEqual(session.state.stack[0].kind, "spell")
        self._resolve_all(session)

        # Negative control 2: spell targeting a player does NOT trigger Leyline of Resonance.
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine._grant_priority("A")
        session.engine.pump()
        neg2 = session.act("pilot:A", {"action_id": f"cast:{bolt.ref}", "targets": ["B"], "pay": "auto"})
        self.assertTrue(neg2.ok, neg2.summary)
        self.assertEqual(len(session.state.stack), 1)
        self.assertEqual(session.state.stack[0].kind, "spell")
        self._resolve_all(session)

        # Negative control 3: spell targeting TWO controlled creatures does NOT trigger Leyline of Resonance.
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine._grant_priority("A")
        session.engine.pump()
        neg3 = session.act(
            "pilot:A",
            {
                "action_id": f"cast:{twin.ref}",
                "targets": [g1.ref, g2.ref],
                "damage_allocation": {g1.ref: 1, g2.ref: 1},
                "pay": "auto",
            },
        )
        self.assertTrue(neg3.ok, neg3.summary)
        self.assertEqual(len(session.state.stack), 1)
        self.assertEqual(session.state.stack[0].kind, "spell")
        self._resolve_all(session)
        assert_replay_hash_match(self, self, session)

    def test_leyline_opening_hand_enter_singularity_e2e_catalog_action(self) -> None:
        singularity = require_catalog_card(self, self.db, "Leyline of Singularity")
        self.assertEqual(singularity.oracle_id, "bc9f159b-984d-4b9f-8904-b38b5cb79636")
        for profile in ("commander_duel", "commander_review", "traditional"):
            s_ir = compile_oracle_card(
                singularity,
                capability_registry=self.registry,
                capability_profile=profile,
            )
            self.assertEqual(s_ir.status, "exact", f"{profile}: {s_ir.material_residuals}")
            self.assertEqual(s_ir.material_residuals, ())

        sentinel = make_unique_sentinel("leyline-opening-hand-enter", "singularity")
        session = self._opening_session(84301130, {"A": ["Leyline of Singularity"]})
        card = self._hand_card(session, "Leyline of Singularity", "A")
        card.ref = sentinel
        self._keep_all(session)

        # Pre-turn-1 opening.hand window + privacy + negative rollback controls.
        self.assertFalse(session.state.started)
        self.assertEqual(session.state.pending_decision.kind, "opening.hand")
        self.assertEqual(list(session.state.pending_decision.actors), ["A"])
        assert_sentinel_hidden(self, session, sentinel, ("pilot:B", "pilot:C", "pilot:D"))
        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act("pilot:B", {"action_id": "choose", "choices": {"refs": [sentinel]}}),
        )
        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act("pilot:A", {"action_id": "choose", "choices": {"refs": [sentinel, sentinel]}}),
        )
        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act("pilot:A", {"action_id": "choose", "choices": {"refs": ["unknown-ref"]}}),
        )

        # Traverse unmodified legal offer -> battlefield before turn 1.
        packet_a = session.packet("pilot:A", full=True)
        choose_action = _opening_legal_action(packet_a, action_id="choose")
        self.assertIsNotNone(choose_action)
        res = session.act("pilot:A", {"action_id": "choose", "choices": {"refs": [sentinel]}})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(session.state.cards[card.object_id].zone, "battlefield")
        self.assertTrue(session.state.started)
        self.assertEqual(session.state.turn_sequence, 1)
        assert_replay_hash_match(self, self, session)

        # Advance to main phase; stage lands, snow creature, same-name bears across controllers, removal, and sentinel.
        self._advance_to_main(session)
        plains1 = self._add_catalog_card(session, "Generic Bound Plains", seat="A", zone="battlefield", ref="los-plains-a1")
        plains2 = self._add_catalog_card(session, "Generic Bound Plains", seat="A", zone="battlefield", ref="los-plains-a2")
        druid = self._add_catalog_card(session, "Boreal Druid", seat="A", zone="battlefield", ref="los-druid-a1")
        b1 = self._add_catalog_card(session, "Grizzly Bears", seat="A", zone="battlefield", ref="los-bears-a1")
        b_opp = self._add_catalog_card(session, "Grizzly Bears", seat="B", zone="battlefield", ref="los-bears-b1")
        disenchant = self._add_catalog_card(session, "Disenchant", seat="A", zone="hand", ref="los-disenchant-a1")
        hidden_c = self._add_catalog_card(session, "Grizzly Bears", seat="C", zone="hand", ref="sentinel-los-c-hand-4b81f2a7")
        hidden_c.known_to = ["C"]
        session.state.players["A"].mana_pool.update({"W": 1, "C": 1})
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine._grant_priority("A")
        session.engine.pump()

        # Lands stay nonlegendary (no legend rule conflict).
        for land in (plains1, plains2):
            _types, _subtypes, supertypes = session.engine._effective_type_parts(land)
            self.assertNotIn("legendary", supertypes)
        # 2006-02-01 ruling: adding legendary preserves existing Snow supertype.
        _d_types, _d_subtypes, druid_supertypes = session.engine._effective_type_parts(druid)
        self.assertIn("snow", druid_supertypes)
        self.assertIn("legendary", druid_supertypes)
        # Leyline itself and both players' Grizzly Bears are legendary; different controllers do not conflict.
        live_ley = session.state.cards[card.object_id]
        for perm in (live_ley, b1, b_opp):
            _p_types, _p_subtypes, p_supertypes = session.engine._effective_type_parts(perm)
            self.assertIn("legendary", p_supertypes)
        self.assertEqual(session.state.pending_decision.kind, "priority")
        assert_sentinel_hidden(self, session, hidden_c.ref, ("pilot:A", "pilot:B", "pilot:D"))

        # Add a second Grizzly Bears for seat A -> CR 704.5j legend rule decision!
        b2 = self._add_catalog_card(session, "Grizzly Bears", seat="A", zone="battlefield", ref="los-bears-a2")
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine._grant_priority("A")
        session.engine.pump()
        self.assertEqual(session.state.pending_decision.kind, "state.legend")
        self.assertEqual(list(session.state.pending_decision.actors), ["A"])
        offered = set(session.state.pending_decision.payload_by_actor["A"]["keep_one"])
        self.assertEqual(offered, {b1.ref, b2.ref})

        # Negative rollback controls: wrong seat and opponent's Grizzly Bears ref leave hash unchanged.
        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act("pilot:B", {"action_id": "choose", "card": b1.ref}),
        )
        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act("pilot:A", {"action_id": "choose", "card": b_opp.ref}),
        )

        # Keep b1 -> b2 goes to graveyard, b1 and b_opp remain on battlefield.
        keep_res = session.act("pilot:A", {"action_id": "choose", "card": b1.ref})
        self.assertTrue(keep_res.ok, keep_res.summary)
        self.assertEqual(session.state.cards[b1.object_id].zone, "battlefield")
        self.assertEqual(session.state.cards[b2.object_id].zone, "graveyard")
        self.assertEqual(session.state.cards[b_opp.object_id].zone, "battlefield")
        self.assertEqual(session.state.pending_decision.kind, "priority")
        assert_replay_hash_match(self, self, session)

        # Destroy Leyline of Singularity via real Disenchant offer -> legendary disappears, Snow stays.
        a_packet = session.packet("pilot:A", full=True)
        self.assertIsNotNone(find_legal_action(a_packet, action_id=f"cast:{disenchant.ref}"))
        cast_res = session.act(
            "pilot:A",
            {"action_id": f"cast:{disenchant.ref}", "targets": [card.ref], "pay": "auto"},
        )
        self.assertTrue(cast_res.ok, cast_res.summary)
        self._resolve_all(session)
        self.assertEqual(session.state.cards[card.object_id].zone, "graveyard")
        _b_types, _b_subtypes, b1_after = session.engine._effective_type_parts(b1)
        _d_types, _d_subtypes, druid_after = session.engine._effective_type_parts(druid)
        self.assertNotIn("legendary", b1_after)
        self.assertNotIn("legendary", druid_after)
        self.assertIn("snow", druid_after)
        assert_sentinel_hidden(self, session, hidden_c.ref, ("pilot:A", "pilot:B", "pilot:D"))
        assert_replay_hash_match(self, self, session)

    def test_leyline_opening_hand_enter_singularity_multi_opening_and_tokens_e2e(self) -> None:
        session = self._opening_session(84301131, {"A": ["Leyline of Singularity", "Leyline of Singularity"]})
        opening_leys = [
            session.state.cards[oid]
            for oid in session.state.players["A"].zones["hand"]
            if session.state.cards[oid].printed_name == "Leyline of Singularity"
        ]
        self.assertEqual(len(opening_leys), 2)
        opening_refs = [c.ref for c in opening_leys]
        self._keep_all(session)

        self.assertFalse(session.state.started)
        self.assertEqual(session.state.pending_decision.kind, "opening.hand")
        for ref in opening_refs:
            assert_sentinel_hidden(self, session, ref, ("pilot:B", "pilot:C", "pilot:D"))

        packet_a = session.packet("pilot:A", full=True)
        self.assertIsNotNone(_opening_legal_action(packet_a, action_id="choose"))
        res1 = session.act("pilot:A", {"action_id": "choose", "choices": {"refs": [opening_refs[0]]}})
        self.assertTrue(res1.ok, res1.summary)
        self.assertFalse(session.state.started)
        self.assertEqual(session.state.pending_decision.kind, "opening.hand")
        packet_a2 = session.packet("pilot:A", full=True)
        self.assertIsNotNone(_opening_legal_action(packet_a2, action_id="choose"))
        res2 = session.act("pilot:A", {"action_id": "choose", "choices": {"refs": [opening_refs[1]]}})
        self.assertTrue(res2.ok, res2.summary)

        # 2013-07-01 ruling: both enter before turn 1; legend rule triggers right after upkeep starts.
        self.assertTrue(session.state.started)
        self.assertEqual((session.state.active_player, session.state.step), ("A", "upkeep"))
        self.assertEqual(session.state.pending_decision.kind, "state.legend")
        self.assertEqual(list(session.state.pending_decision.actors), ["A"])
        self.assertEqual(
            set(session.state.pending_decision.payload_by_actor["A"]["keep_one"]),
            set(opening_refs),
        )
        keep_ley = opening_leys[0]
        drop_ley = opening_leys[1]
        assert_rollback_unchanged(
            self,
            session,
            lambda: session.act("pilot:B", {"action_id": "choose", "card": keep_ley.ref}),
        )
        l_res = session.act("pilot:A", {"action_id": "choose", "card": keep_ley.ref})
        self.assertTrue(l_res.ok, l_res.summary)
        self.assertEqual(session.state.cards[keep_ley.object_id].zone, "battlefield")
        self.assertEqual(session.state.cards[drop_ley.object_id].zone, "graveyard")
        assert_replay_hash_match(self, self, session)

        # 2013-07-01 ruling: two creature tokens with the same name trigger CR 704.5j legend rule.
        self._advance_to_main(session)
        tok1_ref, = session.engine.create_token(
            "A",
            name="Bear Cub",
            characteristics={"type_line": "Token Creature \u2014 Bear", "power": "2", "toughness": "2", "colors": ["G"]},
            reason="Leyline of Singularity token legend-rule ruling test",
        )
        tok2_ref, = session.engine.create_token(
            "A",
            name="Bear Cub",
            characteristics={"type_line": "Token Creature \u2014 Bear", "power": "2", "toughness": "2", "colors": ["G"]},
            reason="Leyline of Singularity token legend-rule ruling test",
        )
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine._grant_priority("A")
        session.engine.pump()
        self.assertEqual(session.state.pending_decision.kind, "state.legend")
        self.assertEqual(
            set(session.state.pending_decision.payload_by_actor["A"]["keep_one"]),
            {tok1_ref, tok2_ref},
        )
        t_res = session.act("pilot:A", {"action_id": "choose", "card": tok1_ref})
        self.assertTrue(t_res.ok, t_res.summary)
        battlefield_cubs = [
            oid for oid in session.state.players["A"].zones["battlefield"]
            if session.state.cards[oid].printed_name == "Bear Cub"
        ]
        self.assertEqual(len(battlefield_cubs), 1)
        self.assertEqual(session.state.cards[battlefield_cubs[0]].ref, tok1_ref)
        assert_replay_hash_match(self, self, session)


if __name__ == "__main__":
    unittest.main()
