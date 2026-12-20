"""Focused live tests for B4w11 (CR 301.5f, 303.4, 303.4d, 303.4i, 303.4m, 201.5a, 201.5b)."""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import keep_all, make_session
from quorune.attachment_references import (
    AttachmentReferenceError,
    AttachmentReferenceKind,
    AttachmentReferenceSpec,
    capture_source_attachment_snapshot,
    resolve_source_attachment,
)
from quorune.attachments import (
    AttachmentRelationError,
    attach_objects,
    attach_to_player,
    attachment_source_allowed,
    detach_object,
)
from quorune.aura.grammar import parse_enchant_line, parse_enchant_lines
from quorune.aura.model import (
    AuraControllerRelation,
    AuraEnchantSubject,
    AuraEntryOutcome,
    SimpleEnchantSpec,
    TypedEnchantSpec,
    enchant_spec_from_dict,
    enchant_spec_to_dict,
)
from quorune.aura.runtime import (
    effect_aura_target_ref,
    legal_aura_target_refs,
    prepare_aura_entry,
    simple_aura_attachment_is_legal,
)
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance, PlayerState
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.source_references import (
    PUBLIC_ZONES,
    SourceReferenceError,
    bind_granted_ability_source_reference,
    substitute_gained_ability_self_name,
)
from quorune.state_based_actions import PermanentSnapshot, evaluate_state_based_actions
from quorune.token_creation import _preflight_aura_token_specs
from scripts.build_test_database import build_fixture_database


PROFILE = "commander_review"


def _fixture_card(
    oracle_id: str,
    name: str,
    type_line: str,
    oracle_text: str,
    *,
    mana_cost: str = "{1}",
    mana_value: float = 1.0,
    power: str | None = None,
    toughness: str | None = None,
    colors: list[str] | None = None,
    keywords: list[str] | None = None,
) -> dict:
    return {
        "oracle_id": oracle_id,
        "name": name,
        "mana_cost": mana_cost,
        "mana_value": mana_value,
        "type_line": type_line,
        "oracle_text": oracle_text,
        "power": power,
        "toughness": toughness,
        "loyalty": None,
        "defense": None,
        "colors": list(colors or []),
        "color_identity": list(colors or []),
        "keywords": list(keywords or []),
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
        "faces": [],
        "raw": {},
    }


def _make_card(
    object_id: str,
    ref: str,
    *,
    owner: str = "A",
    controller: str | None = None,
    zone: str = "battlefield",
    oracle_id: str | None = None,
) -> CardInstance:
    return CardInstance(
        object_id,
        ref,
        oracle_id or f"oracle-{object_id}",
        object_id,
        owner,
        controller or owner,
        zone,
    )


class _SimpleAuraHost:
    def __init__(self, cards, players, specs_by_id, data_by_id):
        self.state = SimpleNamespace(cards=cards, players=players)
        self._specs_by_id = specs_by_id
        self._data_by_id = data_by_id

    def _effective_card_data(self, card):
        return self._data_by_id[card.object_id]

    def _type_parts(self, type_line):
        from quorune.characteristic_evaluation import type_parts

        return type_parts(type_line)

    def _compiled_enchant_spec(self, card, *, face_name=None):
        del face_name
        specs = self._specs_by_id.get(card.object_id, ())
        return specs[0] if specs else None

    def _compiled_enchant_specs(self, card, *, face_name=None):
        del face_name
        return self._specs_by_id.get(card.object_id, ())

    def _target_candidate_rows(self, controller, group):
        del controller
        rows = []
        if "player" in group.categories:
            for seat, player in self.state.players.items():
                if player.in_game:
                    rows.append({"category": "player", "ref": seat, "player": player})
        if "permanent" in group.categories or "card" in group.categories:
            for obj in self.state.cards.values():
                if obj.zone in group.zones:
                    rows.append(
                        {
                            "category": "permanent" if obj.zone == "battlefield" else "card",
                            "ref": obj.ref,
                            "card": obj,
                        }
                    )
        return rows

    def _target_row_matches(self, controller, group, row, *, source_ref, as_target=True):
        del as_target
        if row["category"] == "player":
            seat = row["ref"]
            if group.player_relation == "opponent" and seat == controller:
                return False
            if group.player_relation == "you" and seat != controller:
                return False
            return True
        obj = row["card"]
        if group.source_exclusion and obj.ref == source_ref:
            return False
        if group.controller_relation == "you" and obj.controller != controller:
            return False
        if group.controller_relation == "opponent" and obj.controller == controller:
            return False
        data = self._data_by_id[obj.object_id]
        types, subtypes, supertypes = self._type_parts(data["type_line"])
        if group.types_all and not set(group.types_all).issubset(types):
            return False
        if group.types_any and not (set(group.types_any) & types):
            return False
        if group.subtypes_any and not (set(group.subtypes_any) & subtypes):
            return False
        if group.supertypes_any and not (set(group.supertypes_any) & supertypes):
            return False
        if group.colors_none and (set(group.colors_none) & set(data.get("colors", ()))):
            return False
        if group.colors_any and not (set(group.colors_any) & set(data.get("colors", ()))):
            return False
        return True


class RulesB4W11Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        fixture_path = Path(cls.temporary.name) / "b4w11-cards.json"
        db_path = Path(cls.temporary.name) / "b4w11.sqlite3"
        fixture_path.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "cards": [
                        _fixture_card(
                            "b4w11:cmd",
                            "Isamaru, Hound of Konda",
                            "Legendary Creature — Dog",
                            "",
                            mana_cost="{W}",
                            power="2",
                            toughness="2",
                            colors=["W"],
                        ),
                        _fixture_card(
                            "b4w11:plains",
                            "Plains",
                            "Basic Land — Plains",
                            "{T}: Add {W}.",
                            mana_cost="",
                            mana_value=0.0,
                        ),
                        _fixture_card(
                            "b4w11:bear",
                            "Grizzly Bears",
                            "Creature — Bear",
                            "",
                            mana_cost="{1}{G}",
                            mana_value=2.0,
                            power="2",
                            toughness="2",
                            colors=["G"],
                        ),
                        _fixture_card(
                            "b4w11:non-equip",
                            "B4W11 Non-Equipment Banner",
                            "Enchantment",
                            "Equipped creature gets +2/+2 and has flying.",
                            mana_cost="{2}",
                            mana_value=2.0,
                        ),
                        _fixture_card(
                            "b4w11:non-aura",
                            "B4W11 Non-Aura Sigil",
                            "Artifact",
                            "Enchanted creature gets +2/+2.",
                            mana_cost="{2}",
                            mana_value=2.0,
                        ),
                        _fixture_card(
                            "b4w11:equip-enchanted",
                            "B4W11 Enchanted Blade",
                            "Artifact — Equipment",
                            "Enchanted creature gets +1/+1.\nEquip {1}",
                            mana_cost="{2}",
                            mana_value=2.0,
                            keywords=["Equip"],
                        ),
                        _fixture_card(
                            "b4w11:non-aura-player",
                            "B4W11 Non-Aura Curse Relic",
                            "Artifact",
                            "Creatures enchanted player controls attack each combat if able.",
                            mana_cost="{2}",
                            mana_value=2.0,
                        ),
                    ],
                    "rulings": [],
                }
            ),
            encoding="utf-8",
        )
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "B4W11 White",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    def _make_engine(self, seed: int):
        game = make_session(self.db, self.deck, self.deck, players=4, seed=seed, auto_pass_empty=False)
        keep_all(game)
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        cards = tuple(
            self.db.lookup(name, fuzzy=False)
            for name in (
                "B4W11 Non-Equipment Banner",
                "B4W11 Non-Aura Sigil",
                "B4W11 Enchanted Blade",
                "B4W11 Non-Aura Curse Relic",
                "Grizzly Bears",
            )
        )
        register_generated_programs(
            self.db,
            game.engine.semantics,
            cards,
            capability_registry=self.registry,
            capability_profile=PROFILE,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        return game

    def _add_card(self, engine, name: str, *, seat: str = "A", zone: str = "battlefield") -> CardInstance:
        record = self.db.lookup(name, fuzzy=False)
        oid = f"b4w11-{len(engine.state.cards) + 1}"
        ref = f"B{len(engine.state.cards) + 1}"
        card = CardInstance(
            oid,
            ref,
            record.oracle_id,
            record.name,
            seat,
            seat,
            zone,
            zone_timestamp=engine._next_zone_timestamp(),
        )
        engine.state.cards[oid] = card
        engine.state.players[seat].zones[zone].append(oid)
        return card

    def test_b4w11_301_5f_non_equipment_equipped_creature_live_engine(self):
        record = self.db.lookup("B4W11 Non-Equipment Banner", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)

        game = self._make_engine(30150601)
        engine = game.engine
        banner = self._add_card(engine, "B4W11 Non-Equipment Banner")
        bear = self._add_card(engine, "Grizzly Bears")
        land = self._add_card(engine, "Plains")

        # Positive: non-Equipment attached to creature grants +2/+2 and Flying.
        attach_objects(
            engine.state.cards,
            banner,
            bear,
            source_timestamp=engine._next_zone_timestamp(),
            players=engine.state.players,
        )
        boosted = engine._effective_card_data(bear)
        self.assertEqual("4", boosted["power"])
        self.assertEqual("4", boosted["toughness"])
        self.assertIn("Flying", boosted["keywords"])

        # Negative: non-Equipment attached to non-creature Land grants nothing.
        attach_objects(
            engine.state.cards,
            banner,
            land,
            source_timestamp=engine._next_zone_timestamp(),
            players=engine.state.players,
        )
        unboosted_bear = engine._effective_card_data(bear)
        self.assertEqual("2", unboosted_bear["power"])
        self.assertEqual("2", unboosted_bear["toughness"])
        self.assertNotIn("Flying", unboosted_bear["keywords"])
        land_data = engine._effective_card_data(land)
        self.assertNotIn("Flying", land_data.get("keywords", ()))

        # Interaction: reattach to creature, verify LKI via resolve_source_attachment after source leaves.
        attach_objects(
            engine.state.cards,
            banner,
            bear,
            source_timestamp=engine._next_zone_timestamp(),
            players=engine.state.players,
        )
        spec = AttachmentReferenceSpec(AttachmentReferenceKind.EQUIPPED, "creature")
        snapshot = capture_source_attachment_snapshot(
            engine.state.cards, banner, AttachmentReferenceKind.EQUIPPED, players=engine.state.players
        )
        orig_logical = banner.logical_object_id
        engine.move_card(banner.object_id, "graveyard", log=False)
        self.assertEqual("2", engine._effective_card_data(bear)["power"])
        self.assertIs(
            resolve_source_attachment(
                engine.state.cards,
                snapshot.to_dict(),
                spec,
                source_object_id=banner.object_id,
                source_logical_object_id=orig_logical,
                players=engine.state.players,
            ),
            bear,
        )
        # Wrong relation fails closed.
        with self.assertRaises(AttachmentReferenceError):
            resolve_source_attachment(
                engine.state.cards,
                snapshot.to_dict(),
                AttachmentReferenceSpec(AttachmentReferenceKind.ENCHANTED, "creature"),
                source_object_id=banner.object_id,
                source_logical_object_id=orig_logical,
            )

    def test_b4w11_303_4m_non_aura_enchanted_object_and_player_live_engine(self):
        for name in ("B4W11 Non-Aura Sigil", "B4W11 Enchanted Blade", "B4W11 Non-Aura Curse Relic"):
            ir = compile_oracle_card(
                self.db.lookup(name, fuzzy=False), capability_registry=self.registry, capability_profile=PROFILE
            )
            self.assertEqual("exact", ir.status, ir.material_residuals)

        game = self._make_engine(30341301)
        engine = game.engine
        sigil = self._add_card(engine, "B4W11 Non-Aura Sigil")
        blade = self._add_card(engine, "B4W11 Enchanted Blade")
        relic = self._add_card(engine, "B4W11 Non-Aura Curse Relic")
        bear_a = self._add_card(engine, "Grizzly Bears", seat="A")
        bear_b = self._add_card(engine, "Grizzly Bears", seat="B")
        land_a = self._add_card(engine, "Plains", seat="A")

        # Positive: non-Aura Artifact & Equipment both apply "Enchanted creature" bonuses.
        attach_objects(engine.state.cards, sigil, bear_a, source_timestamp=engine._next_zone_timestamp(), players=engine.state.players)
        self.assertEqual("4", engine._effective_card_data(bear_a)["power"])
        attach_objects(engine.state.cards, blade, bear_a, source_timestamp=engine._next_zone_timestamp(), players=engine.state.players)
        self.assertEqual("5", engine._effective_card_data(bear_a)["power"])
        self.assertEqual("5", engine._effective_card_data(bear_a)["toughness"])

        # Negative: attaching non-Aura to non-creature Land grants nothing.
        attach_objects(engine.state.cards, sigil, land_a, source_timestamp=engine._next_zone_timestamp(), players=engine.state.players)
        self.assertEqual("3", engine._effective_card_data(bear_a)["power"])
        detach_object(engine.state.cards, blade, players=engine.state.players)
        self.assertEqual("2", engine._effective_card_data(bear_a)["power"])

        # Interaction: non-Aura attached to a player applies "enchanted player" attack requirement.
        attach_to_player(
            engine.state.cards,
            engine.state.players,
            relic,
            "B",
            source_timestamp=engine._next_zone_timestamp(),
        )
        from quorune.errors import GameRuleError
        from quorune.rules.enchanted_player_requirements import enchanted_player_attacker_requirements

        reqs_b = enchanted_player_attacker_requirements(engine, bear_b, error_type=GameRuleError)
        reqs_a = enchanted_player_attacker_requirements(engine, bear_a, error_type=GameRuleError)
        self.assertTrue(any(relic.logical_object_id in req.requirement_id for req in reqs_b))
        self.assertEqual((), reqs_a)
        detach_object(engine.state.cards, relic, players=engine.state.players)
        self.assertEqual((), enchanted_player_attacker_requirements(engine, bear_b, error_type=GameRuleError))

        # Verify LKI resolution for non-Aura enchanted reference.
        attach_objects(engine.state.cards, sigil, bear_a, source_timestamp=engine._next_zone_timestamp(), players=engine.state.players)
        snap = capture_source_attachment_snapshot(
            engine.state.cards, sigil, AttachmentReferenceKind.ENCHANTED, players=engine.state.players
        )
        orig_logical = sigil.logical_object_id
        engine.move_card(sigil.object_id, "exile", log=False)
        self.assertIs(
            resolve_source_attachment(
                engine.state.cards,
                snap.to_dict(),
                AttachmentReferenceSpec(AttachmentReferenceKind.ENCHANTED, "creature"),
                source_object_id=sigil.object_id,
                source_logical_object_id=orig_logical,
                players=engine.state.players,
            ),
            bear_a,
        )

    def test_b4w11_303_4_typed_player_graveyard_and_compound_enchant_grammar(self):
        player_spec = parse_enchant_line("Enchant player")
        self.assertIsInstance(player_spec, TypedEnchantSpec)
        self.assertIs(player_spec.subject, AuraEnchantSubject.PLAYER)
        self.assertEqual(player_spec, enchant_spec_from_dict(enchant_spec_to_dict(player_spec)))

        opp_spec = parse_enchant_line("Enchant opponent")
        self.assertIsInstance(opp_spec, TypedEnchantSpec)
        self.assertIs(opp_spec.player_relation, AuraControllerRelation.OPPONENT)

        gy_spec = parse_enchant_line("Enchant creature card in a graveyard")
        self.assertIsInstance(gy_spec, TypedEnchantSpec)
        self.assertIs(gy_spec.subject, AuraEnchantSubject.GRAVEYARD_CARD)
        self.assertEqual(("creature",), gy_spec.types_all)

        compound = parse_enchant_lines(["Enchant creature", "Enchant artifact"])
        self.assertIsInstance(compound, TypedEnchantSpec)
        self.assertEqual(("artifact", "creature"), compound.types_all)

        # Unsupported shapes fail closed.
        for unsupported in (
            "Enchant creature card in your graveyard",
            "Enchant permanent in a graveyard",
            "Enchant player who controls an artifact",
        ):
            self.assertIsNone(parse_enchant_line(unsupported))

        # Live legality filtering across player, opponent, and graveyard-card subjects.
        aura = _make_card("aura", "A1", owner="A", zone="battlefield")
        gy_creature = _make_card("gyc", "G1", owner="B", zone="graveyard")
        gy_land = _make_card("gyl", "G2", owner="B", zone="graveyard")
        bf_creature = _make_card("bfc", "C1", owner="B", zone="battlefield")
        cards = {c.object_id: c for c in (aura, gy_creature, gy_land, bf_creature)}
        players = {"A": PlayerState("A", "A"), "B": PlayerState("B", "B")}
        data = {
            aura.object_id: {"type_line": "Enchantment — Aura", "colors": []},
            gy_creature.object_id: {"type_line": "Creature — Bear", "colors": ["G"]},
            gy_land.object_id: {"type_line": "Land — Forest", "colors": []},
            bf_creature.object_id: {"type_line": "Creature — Bear", "colors": ["G"]},
        }
        host = _SimpleAuraHost(cards, players, {}, data)
        self.assertEqual(("A", "B"), legal_aura_target_refs(host, aura, player_spec, controller="A", as_target=False))
        self.assertEqual(("B",), legal_aura_target_refs(host, aura, opp_spec, controller="A", as_target=False))
        self.assertEqual(("G1",), legal_aura_target_refs(host, aura, gy_spec, controller="A", as_target=False))

    def test_b4w11_303_4d_self_attachment_creature_aura_sba_and_rejections(self):
        # Creature-Auras and battle-Auras cannot legally enchant anything.
        self.assertFalse(attachment_source_allowed({"enchantment", "creature"}, {"aura"}, enchanting=True))
        self.assertFalse(attachment_source_allowed({"battle"}, {"aura"}, enchanting=True))
        self.assertTrue(attachment_source_allowed({"enchantment"}, {"aura"}, enchanting=True))

        # Self-attachment rejected atomically and deemed illegal by simple_aura_attachment_is_legal.
        aura = _make_card("aura", "A1", owner="A", zone="battlefield")
        cards = {aura.object_id: aura}
        players = {"A": PlayerState("A", "A")}
        with self.assertRaises(AttachmentRelationError):
            attach_objects(cards, aura, aura, source_timestamp=1, players=players)
        self.assertIsNone(aura.attached_to)

        # Force malformed self-reference in memory and verify legality rejects it.
        aura.attached_to = aura.object_id
        aura.attachments.append(aura.object_id)
        host = _SimpleAuraHost(
            cards,
            players,
            {aura.object_id: (SimpleEnchantSpec("permanent"),)},
            {aura.object_id: {"type_line": "Enchantment — Aura", "colors": []}},
        )
        self.assertFalse(simple_aura_attachment_is_legal(host, aura))

        # SBA: creature-Aura attached to a creature goes to graveyard (detach is folded into
        # the zone move per state_based_actions.py). Non-Aura creature attached is detached only.
        batch = evaluate_state_based_actions(
            objects=(),
            permanents=(
                PermanentSnapshot(
                    object_id="caura",
                    controller="A",
                    card_types=("enchantment", "creature"),
                    subtypes=("aura",),
                    attached_to="bear",
                    attachment_legal=True,
                    toughness=2,
                ),
                PermanentSnapshot(
                    object_id="creq",
                    controller="A",
                    card_types=("artifact", "creature"),
                    subtypes=("equipment",),
                    attached_to="bear",
                    attachment_legal=True,
                    toughness=2,
                ),
                PermanentSnapshot(
                    object_id="selfaura",
                    controller="A",
                    card_types=("enchantment",),
                    subtypes=("aura",),
                    attached_to="selfaura",
                    attachment_legal=False,
                ),
                PermanentSnapshot(
                    object_id="unatt",
                    controller="A",
                    card_types=("enchantment",),
                    subtypes=("aura",),
                    attached_to=None,
                    attachment_legal=None,
                ),
            )
        )
        self.assertIn("caura", batch.put_in_graveyard)
        self.assertNotIn("caura", batch.detach)
        self.assertIn("creq", batch.detach)
        self.assertNotIn("creq", batch.put_in_graveyard)
        self.assertIn("selfaura", batch.put_in_graveyard)
        self.assertNotIn("selfaura", batch.detach)
        self.assertIn("unatt", batch.put_in_graveyard)

    def test_b4w11_303_4i_undefined_or_illegal_aura_entry_typed_specs_and_tokens(self):
        self.assertIsNone(effect_aura_target_ref({}))
        self.assertEqual("", effect_aura_target_ref({"_aura_target_ref": None}))
        self.assertEqual("C1", effect_aura_target_ref({"_aura_target_ref": "C1"}))

        nonblack = parse_enchant_line("Enchant nonblack creature")
        self.assertIsInstance(nonblack, TypedEnchantSpec)
        opp_spec = parse_enchant_line("Enchant opponent")
        self.assertIsInstance(opp_spec, TypedEnchantSpec)

        black_creature = _make_card("bc", "BC1", owner="B", zone="battlefield")
        players = {"A": PlayerState("A", "A"), "B": PlayerState("B", "B")}

        for origin, expected_outcome in (
            ("stack", AuraEntryOutcome.MOVE_TO_GRAVEYARD),
            ("graveyard", AuraEntryOutcome.REMAIN_IN_ZONE),
            ("hand", AuraEntryOutcome.REMAIN_IN_ZONE),
            ("exile", AuraEntryOutcome.REMAIN_IN_ZONE),
        ):
            aura = _make_card(f"aura-{origin}", f"AU-{origin}", owner="A", zone=origin)
            cards = {aura.object_id: aura, black_creature.object_id: black_creature}
            data = {
                aura.object_id: {"type_line": "Enchantment — Aura", "colors": []},
                black_creature.object_id: {"type_line": "Creature — Zombie", "colors": ["B"]},
            }
            host = _SimpleAuraHost(cards, players, {aura.object_id: (nonblack,)}, data)

            # Explicitly undefined target ("").
            plan_undef = prepare_aura_entry(
                host, aura, spec=nonblack, controller="A", target_ref="", resolving_as_spell=False
            )
            self.assertIs(plan_undef.outcome, expected_outcome)

            # Illegal target (black creature fails "Enchant nonblack creature").
            plan_illegal = prepare_aura_entry(
                host, aura, spec=nonblack, controller="A", target_ref="BC1", resolving_as_spell=False
            )
            self.assertIs(plan_illegal.outcome, expected_outcome)

            # No legal targets at all with omitted target_ref.
            plan_none = prepare_aura_entry(
                host, aura, spec=nonblack, controller="A", target_ref=None, resolving_as_spell=False
            )
            self.assertIs(plan_none.outcome, expected_outcome)

            # Self-target on Enchant opponent is illegal.
            plan_self = prepare_aura_entry(
                host, aura, spec=opp_spec, controller="A", target_ref="A", resolving_as_spell=False
            )
            self.assertIs(plan_self.outcome, expected_outcome)

        # Token Aura with TypedEnchantSpec is NOT created when no legal object or target is undefined/illegal.
        preview = _make_card("tok", "TOK1", owner="A", zone="battlefield")
        token_host = _SimpleAuraHost(
            {black_creature.object_id: black_creature},
            players,
            {},
            {
                preview.object_id: {"type_line": "Enchantment — Aura", "colors": []},
                black_creature.object_id: {"type_line": "Creature — Zombie", "colors": ["B"]},
            },
        )
        token_host._compiled_enchant_spec = lambda card, face_name=None: nonblack
        token_host.active_seats = ("A", "B")
        import quorune.token_creation as tc
        from unittest.mock import patch

        with patch.object(tc, "_preview_token_for_preflight", return_value=(preview, "tok-oracle")):
            created = _preflight_aura_token_specs(
                token_host,
                "A",
                [
                    {"quantity": 1, "name": "Test Aura", "type_line": "Enchantment — Aura"},
                    {"quantity": 1, "name": "Test Aura", "type_line": "Enchantment — Aura", "aura_target_ref": "BC1"},
                    {"quantity": 1, "name": "Test Aura", "type_line": "Enchantment — Aura", "aura_target_ref": ""},
                ],
            )
        self.assertEqual((), created)

    def test_b4w11_201_5a_granted_source_ref_copy_and_public_zone_rebind_matrix(self):
        ref = bind_granted_ability_source_reference(
            granting_source_object_id="gutter-1@0",
            printed_name="Gutter Grime",
            granted_to_object_id="ooze-1@0",
        )
        # Same-name impostor never matches; renamed granting source still matches.
        self.assertTrue(ref.matches_object("gutter-1@0", printed_name="Other Name"))
        self.assertFalse(ref.matches_object("gutter-2@0", printed_name="Gutter Grime"))

        # Copying onto a second object preserves granting source binding.
        copied = ref.copy_to_new_object("ooze-2@0")
        self.assertEqual("ooze-2@0", copied.granted_to_object_id)
        self.assertTrue(copied.matches_object("gutter-1@0"))
        self.assertFalse(copied.matches_object("gutter-2@0"))

        # Unrelated move does NOT rebind.
        self.assertEqual(
            "gutter-1@0",
            copied.rebind_after_public_zone_move(
                "gutter-1@1", to_zone="exile", moved_by_granted_ability=False
            ).current_object_id,
        )

        # Move by the granted ability itself rebinds across every public zone and survives further copies.
        for zone in sorted(PUBLIC_ZONES):
            rebound = copied.rebind_after_public_zone_move(
                f"gutter-1@{zone}", to_zone=zone, moved_by_granted_ability=True
            )
            self.assertTrue(rebound.matches_object(f"gutter-1@{zone}"))
            self.assertFalse(rebound.matches_object("gutter-1@0"))
            re_copied = rebound.copy_to_new_object("ooze-3@0")
            self.assertTrue(re_copied.matches_object(f"gutter-1@{zone}"))
            self.assertEqual("gutter-1@0", re_copied.granting_source_object_id)

        # Non-public zones fail closed.
        for zone in ("hand", "library", "sideboard"):
            with self.assertRaises(SourceReferenceError):
                copied.rebind_after_public_zone_move(
                    "gutter-1@hidden", to_zone=zone, moved_by_granted_ability=True
                )

    def test_b4w11_201_5b_gained_ability_self_name_substitution_and_hyphen_boundary(self):
        # Shortened and full CR 201.5c forms both substitute.
        self.assertEqual(
            "{B}{B}: Regenerate Quicksilver Elemental. Quicksilver Elemental gains flying.",
            substitute_gained_ability_self_name(
                "{B}{B}: Regenerate Skithiryx. Skithiryx, the Blight Dragon gains flying.",
                original_name="Skithiryx, the Blight Dragon",
                recipient_name="Quicksilver Elemental",
            ),
        )
        # Hyphen-boundary regression: short name "Ant" must NOT corrupt "Ant-Man" or "Ant-Man-like".
        self.assertEqual(
            "Clone deals 1 damage. Clone's power rises. Ant-Man and Ant-like stay. Target named Ant stays.",
            substitute_gained_ability_self_name(
                "Ant deals 1 damage. Ant's power rises. Ant-Man and Ant-like stay. Target named Ant stays.",
                original_name="Ant",
                recipient_name="Clone",
            ),
        )
        # Hyphenated source name still substitutes cleanly, including possessives.
        self.assertEqual(
            "Clone's controller draws. Clone deals 2 damage.",
            substitute_gained_ability_self_name(
                "Ant-Man's controller draws. Ant-Man, Scott Lang deals 2 damage.",
                original_name="Ant-Man, Scott Lang",
                recipient_name="Clone",
            ),
        )
        # Backslash-literal recipient and same-name no-op.
        self.assertEqual(
            r"Unit \1 deals 1 damage.",
            substitute_gained_ability_self_name(
                "Glacial Ray deals 1 damage.",
                original_name="Glacial Ray",
                recipient_name=r"Unit \1",
            ),
        )
        self.assertEqual(
            "Glacial Ray deals 1 damage.",
            substitute_gained_ability_self_name(
                "Glacial Ray deals 1 damage.",
                original_name="glacial ray",
                recipient_name="Glacial Ray",
            ),
        )
        # Curly vs straight apostrophe equivalence.
        self.assertEqual(
            "Runeclaw Bear becomes a copy.",
            substitute_gained_ability_self_name(
                "The Ever-Changing ’Dane becomes a copy.",
                original_name="The Ever-Changing 'Dane",
                recipient_name="Runeclaw Bear",
            ),
        )
        # Malformed inputs fail closed.
        with self.assertRaises(SourceReferenceError):
            substitute_gained_ability_self_name(None, original_name="A", recipient_name="B")  # type: ignore[arg-type]
        with self.assertRaises(SourceReferenceError):
            substitute_gained_ability_self_name("A", original_name="A", recipient_name="  ")


if __name__ == "__main__":
    unittest.main()
