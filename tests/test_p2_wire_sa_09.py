"""Compiler wiring and Scryfall rulings tests for ``quorune/compiler/p2_wire_specs/sa_01_14.json``."""

from __future__ import annotations
import scenario_protocol_fixture as scenario

from dataclasses import dataclass, field
import json
from pathlib import Path
import random
from typing import Any
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from capability_registry_support import build_registry_with_caps, build_cap_entry
from session_fixture_support import all_face_blockers as _all_blockers
# Inlined from declarative spec p2_wire_specs/sa_01_14.json
BEST_CH1_TEMPLATE_ID = 'ordinary-saga-chapter-1-v1'
BEST_CH3_TEMPLATE_ID = 'ordinary-saga-chapter-3-v1'
BORG_QUEEN_TRIGGER_TEMPLATE_ID = 'borg-queen-etb-attack-assimilate-v1'
COMMUNICATOR_GRANT_TEMPLATE_ID = 'granted-attack-draw-and-tapped-lands-per-communicator-host-v1'
GUARDIAN_RETURN_TEMPLATE_ID = 'paid-nontoken-sacrifice-next-end-step-owner-return-v1'
SINS_CH2_TEMPLATE_ID = 'sins-of-the-father-chapter-2-v1'
SINS_CH3_TEMPLATE_ID = 'sins-of-the-father-chapter-3-v1'
TPRING_FIGHT_TEMPLATE_ID = 'entry-optional-fight-watched-death-draw-v1'
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.p2_sa_09 import (
    BEST_OF_BOTH_WORLDS_NAME,
    BORG_QUEEN_NAME,
    GUARDIAN_OF_FOREVER_NAME,
    P2_SA_09_CAPABILITIES,
    P2_SA_09_ORACLE_IDS,
    SINS_OF_THE_FATHER_NAME,
    STARFLEET_COMMUNICATOR_NAME,
    TPRING_NAME,
    activate_guardian_of_forever,
    apply_assimilate_type_change,
    count_other_communicator_creatures,
    resolve_best_of_both_worlds_chapter_1,
    resolve_best_of_both_worlds_chapter_3,
    resolve_borg_queen_trigger,
    resolve_guardian_of_forever_delayed_return,
    resolve_sins_of_the_father_chapter_2,
    resolve_sins_of_the_father_chapter_3,
    resolve_starfleet_communicator_attack,
    resolve_tpring_delayed_die_draw,
    resolve_tpring_fight,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

_DB_PATH = resolve_pinned_card_db()
_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_PROFILES = ["traditional", "commander_duel", "commander_review"]
_ALL_CAPS = tuple(sorted(set(P2_SA_09_CAPABILITIES.values())))


def _cap_entry(cap_id: str) -> dict[str, Any]:
    return build_cap_entry(
        cap_id=cap_id,
        official_rules=["603.2", "603.7", "714.3"],
        dependencies=[],
        implementation_components=["quorune.rules.p2_sa_09"],
        summary=f"Bounded contract for {cap_id}.",
        inputs=["card state"],
        positive_tests=["test_p2_wire_sa_09_all_cards_compile_exact"],
        negative_tests=["test_p2_wire_sa_09_fail_closed_missing_capability"],
        interaction_tests=["test_p2_wire_sa_09_all_cards_compile_exact"],
        multiplayer_tests=["test_p2_wire_sa_09_sins_of_the_father_chapters_2_and_3"],
        privacy_tests=["test_p2_wire_sa_09_borg_queen_exile_and_dryad_arbor_ruling"],
        replay_tests=["test_p2_wire_sa_09_all_cards_compile_exact"],
        dependency_fail_closed_rationale="Missing capabilities emit capability:missing blockers.",
        supported_profiles=list(_PROFILES),
        required_evidence=[ "positive", "negative", "interaction", "multiplayer", "privacy", "replay", ],
    )


# ---------------------------------------------------------------------------
# Lightweight state harness for Scryfall rulings behavioral tests
# ---------------------------------------------------------------------------


@dataclass
class _Card:
    object_id: str
    logical_object_id: str
    printed_name: str
    owner: str
    controller: str
    zone: str
    type_line: str
    power: int = 0
    toughness: int = 0
    keywords: frozenset[str] = frozenset()
    is_token: bool = False
    tapped: bool = False
    attached_to: str | None = None
    damage_marked: int = 0
    counters: dict[str, int] = field(default_factory=dict)
    base_type_line: str = ""

    def __post_init__(self) -> None:
        if not self.base_type_line:
            self.base_type_line = self.type_line


@dataclass
class _State:
    cards: dict[str, _Card] = field(default_factory=dict)
    libraries: dict[str, list[str]] = field(default_factory=dict)
    life: dict[str, int] = field(default_factory=lambda: {"p1": 40, "p2": 40, "p3": 40, "p4": 40})
    _card_cls: type[_Card] = _Card


class TestP2WireSa09Compiler(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(str(_DB_PATH))
        cls.reg_with_caps = build_registry_with_caps(_REGISTRY_PATH, _ALL_CAPS, _cap_entry)

    def test_p2_wire_sa_09_all_handlers_autodiscovered(self) -> None:
        handlers = discover_p2_face_handlers()
        registered_faces = {name for h in handlers for name in h.face_names}
        self.assertNotIn(SINS_OF_THE_FATHER_NAME, registered_faces)
        self.assertNotIn(TPRING_NAME, registered_faces)
        self.assertNotIn(GUARDIAN_OF_FOREVER_NAME, registered_faces)
        self.assertNotIn(STARFLEET_COMMUNICATOR_NAME, registered_faces)
        self.assertNotIn(BORG_QUEEN_NAME, registered_faces)
        self.assertNotIn(BEST_OF_BOTH_WORLDS_NAME, registered_faces)
        for name in set(P2_SA_09_CAPABILITIES) - {BEST_OF_BOTH_WORLDS_NAME, BORG_QUEEN_NAME, SINS_OF_THE_FATHER_NAME, TPRING_NAME, GUARDIAN_OF_FOREVER_NAME, STARFLEET_COMMUNICATOR_NAME}:
            self.assertIn(name, registered_faces)

    def test_p2_wire_sa_09_all_cards_compile_exact(self) -> None:
        expected_templates = {
            SINS_OF_THE_FATHER_NAME: {"ordinary-saga-chapter-1-v1", SINS_CH2_TEMPLATE_ID, SINS_CH3_TEMPLATE_ID},
            STARFLEET_COMMUNICATOR_NAME: {
                "fixed-typed-effect-spell-cast-trigger-v1",
                "continuous-attached-fixed-characteristics-granted-ability-v1",
                COMMUNICATOR_GRANT_TEMPLATE_ID,
                "printed-keyword-list-v1",
            },
            TPRING_NAME: {TPRING_FIGHT_TEMPLATE_ID},
            BEST_OF_BOTH_WORLDS_NAME: {BEST_CH1_TEMPLATE_ID, "ordinary-saga-chapter-2-v1", BEST_CH3_TEMPLATE_ID},
            BORG_QUEEN_NAME: {"continuous-fixed-query-anthem-v2", BORG_QUEEN_TRIGGER_TEMPLATE_ID},
            GUARDIAN_OF_FOREVER_NAME: {"printed-keyword-list-v1", GUARDIAN_RETURN_TEMPLATE_ID},
        }
        for card_name, templates in expected_templates.items():
            rec = self.db.lookup(card_name)
            self.assertEqual(rec.oracle_id, P2_SA_09_ORACLE_IDS[card_name])
            ir = compile_oracle_card(rec, capability_registry=self.reg_with_caps)
            self.assertTrue(all(f.exact for f in ir.faces), f"{card_name} should compile exact")
            self.assertEqual({n.template_id for f in ir.faces for n in f.nodes}, templates)
            programs = generated_programs(self.db, rec, capability_registry=self.reg_with_caps)
            if card_name == BEST_OF_BOTH_WORLDS_NAME:
                linked = [p for p in programs if p.provenance.get("template_id") in {
                    BEST_CH1_TEMPLATE_ID, BEST_CH3_TEMPLATE_ID,
                }]
                self.assertEqual(2, len(linked))
                for chapter in linked:
                    self.assertIn(P2_SA_09_CAPABILITIES[card_name], chapter.capability_dependencies)
                    self.assertEqual("linked_exile_return", chapter.effects[0]["op"])
            if card_name == BORG_QUEEN_NAME:
                trigger, = [p for p in programs if p.provenance.get("template_id") == BORG_QUEEN_TRIGGER_TEMPLATE_ID]
                self.assertEqual("permanent.enter", trigger.event)
                self.assertIn(P2_SA_09_CAPABILITIES[card_name], trigger.capability_dependencies)
                self.assertEqual("linked_borg_assimilation", trigger.effects[0]["op"])
                self.assertEqual(3, trigger.effects[0]["schema_version"])
            if card_name == GUARDIAN_OF_FOREVER_NAME:
                paid, = [p for p in programs if p.event == "activate" and p.effects]
                self.assertIsNone(paid.target_schema)
                self.assertIn(P2_SA_09_CAPABILITIES[card_name], paid.capability_dependencies)
                self.assertEqual("schedule_fixed_object_action", paid.effects[0]["op"])
            if card_name == TPRING_NAME:
                fight, = programs
                self.assertEqual(("permanent.enter.self", "battlefield"), (fight.event, fight.active_zone))
                self.assertIn(P2_SA_09_CAPABILITIES[card_name], fight.capability_dependencies)
                self.assertEqual("offer_optional_effect", fight.effects[0]["op"])
            for prog in programs:
                self.assertTrue(prog.key)
                self.assertEqual(prog.oracle_id, P2_SA_09_ORACLE_IDS[card_name])

    def test_p2_wire_sa_09_fail_closed_none_registry(self) -> None:
        for card_name, cap_id in P2_SA_09_CAPABILITIES.items():
            rec = self.db.lookup(card_name)
            ir = compile_oracle_card(rec, capability_registry=None)
            self.assertFalse(all(f.exact for f in ir.faces), f"{card_name} must fail closed for None registry")
            self.assertIn(f"capability:{cap_id}", _all_blockers(ir))

    def test_p2_wire_sa_09_fail_closed_missing_capability(self) -> None:
        for card_name, cap_id in P2_SA_09_CAPABILITIES.items():
            rec = self.db.lookup(card_name)
            reg_missing = build_registry_with_caps(_REGISTRY_PATH, _ALL_CAPS, _cap_entry, include_caps=tuple(c for c in _ALL_CAPS if c != cap_id))
            ir = compile_oracle_card(rec, capability_registry=reg_missing)
            self.assertFalse(
                all(f.exact for f in ir.faces),
                f"{card_name} must fail closed when {cap_id} is missing",
            )
            self.assertIn(f"capability:missing:{cap_id}", _all_blockers(ir))

    def test_p2_wire_sa_09_generated_programs_preserve_existing_exact_nodes(self) -> None:
        for card_name in (
            SINS_OF_THE_FATHER_NAME,
            TPRING_NAME,
            STARFLEET_COMMUNICATOR_NAME,
            BEST_OF_BOTH_WORLDS_NAME,
            BORG_QUEEN_NAME,
            GUARDIAN_OF_FOREVER_NAME,
        ):
            rec = self.db.lookup(card_name)
            programs = generated_programs(self.db, rec, capability_registry=self.reg_with_caps)
            self.assertGreaterEqual(len(programs), 1, f"{card_name} should keep existing lowerable programs")


class RegisteredSacrificeSagaTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.db = CardDatabase(_DB_PATH)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Sacrifice Saga", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _advance_lore(self, game, saga, plan):
        self.cast(game, "A", plan)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        result = game.act("pilot:A", {"action_id": "choose", "objects": [saga.ref], "plan": "PROLIFERATE"})
        self.assertTrue(result.ok, result.summary)

    def test_registered_sacrifice_saga_then_tokens_and_graveyard_result(self):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.haste import has_effective_haste
        from quorune.preflight import semantic_preflight
        from quorune.record import authoritative_state_hash

        deck = DeckDefinition("Sacrifice Saga", [DeckEntry(SINS_OF_THE_FATHER_NAME)], [])
        row, = semantic_preflight(self.db, deck)["cards"]
        self.assertEqual("fully_playable", row["status"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])
        game = self.session(70302140)
        saga = self.add(game.engine, SINS_OF_THE_FATHER_NAME, zone="hand", ref="saga")
        plans = [self.add(game.engine, "Contentious Plan", zone="hand", ref=f"plan-{n}") for n in (2, 3)]
        army = {seat: self.add(game.engine, "Grizzly Bears", seat=seat, ref="bear-" + seat) for seat in "ABCD"}
        old = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="old-bear")
        land = self.add(game.engine, "Mountain", seat="B", zone="graveyard")
        private = self.add(game.engine, "Island", seat="D", zone="hand", ref="private-d")
        scenario.prepare_checkpoint(self, game, saga, mana={"C": 5, "B": 1, "R": 1, "U": 2})
        self.cast(game, "A", saga)
        self.assertEqual("choice.apnap", self.resolve(game).kind)
        for seat in "BCD":
            self.assertEqual(["pilot:" + seat], list(game.pending_principals()))
            if seat != "D":
                self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
            before = authoritative_state_hash(game.state)
            rejected = game.act("pilot:" + seat, {"action_id": "choose", "cards": [army["A"].ref]})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            result = game.act("pilot:" + seat, {"action_id": "choose", "cards": [army[seat].ref]})
            self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[army["A"].object_id].zone)
        self._advance_lore(game, saga, plans[0])
        self.assertIsNone(self.resolve(game))
        tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(3, len(tokens))
        for token in tokens:
            self.assertEqual("A", token.controller)
            self.assertEqual({"klingon", "warrior"}, game.engine._effective_type_parts(token)[1])
            self.assertEqual(["R"], list(game.engine._effective_card_data(token)["colors"]))
            self.assertTrue(has_effective_haste(game.engine, token))
            self.assertEqual((2, 1), tuple(game.engine._numeric_stat(token.object_id, k) for k in ("power", "toughness")))
        self._advance_lore(game, saga, plans[1])
        self.target(game, "A", ["B"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        for card in (army["B"], old, land):
            self.assertEqual("exile", game.state.cards[card.object_id].zone)
        for card in (army["C"], army["D"], saga):
            self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        self.assertEqual([40, 38, 38, 38], [game.state.players[s].life for s in "ABCD"])
        self.replay(game, load=True)

    def test_saga_opponent_quantity_excludes_teammate(self):
        from dataclasses import replace

        game = self.session(70302141)
        game.state.config = replace(game.state.config, format_name="two_headed_giant",
                                    giant_teams=dict(zip("ABCD", "xxyy")))
        saga = self.add(game.engine, SINS_OF_THE_FATHER_NAME, zone="hand", ref="saga")
        plan = self.add(game.engine, "Contentious Plan", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"C": 4, "B": 1, "R": 1, "U": 1})
        self.cast(game, "A", saga)
        self.assertIsNone(self.resolve(game))
        self._advance_lore(game, saga, plan)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, sum(card.is_token and card.zone == "battlefield" for card in game.state.cards.values()))

    def test_only_committed_creature_cards_can_drive_opponent_loss(self):
        from quorune.rules.public_exile_result_model import PublicExileFollowup

        result = PublicExileFollowup.creature_card_opponent_loss()
        self.assertEqual((), result.from_committed_count(0).effects)
        for value in (-1, True, 1.5):
            with self.assertRaises(ValueError):
                result.from_committed_count(value)
        wire = result.to_dict()
        for invalid in ({"schema_version": 1}, {"effect": {"op": "lose_life_each_opponent", "amount": True}}):
            with self.assertRaises(ValueError):
                PublicExileFollowup.from_dict({**wire, **invalid})


class TestP2WireSa09Rulings(unittest.TestCase):
    def test_p2_wire_sa_09_sins_of_the_father_chapters_2_and_3(self) -> None:
        state = _State()
        tokens = resolve_sins_of_the_father_chapter_2(
            state, controller="p1", opponents=["p2", "p3", "p4"]
        )
        self.assertEqual(len(tokens), 3)
        for tok in tokens:
            self.assertTrue(tok.is_token)
            self.assertEqual((tok.power, tok.toughness), (2, 1))
            self.assertIn("haste", tok.keywords)
            self.assertEqual(tok.type_line, "Creature — Klingon Warrior")

        state.cards["c1"] = _Card("c1", "c1", "Bear", "p2", "p2", "graveyard", "Creature — Bear")
        state.cards["c2"] = _Card("c2", "c2", "Bolt", "p2", "p2", "graveyard", "Instant")
        state.cards["c3"] = _Card("c3", "c3", "Dryad", "p2", "p2", "graveyard", "Land Creature — Forest Dryad")
        res = resolve_sins_of_the_father_chapter_3(state, target_player="p2", opponents=["p2", "p3", "p4"])
        self.assertEqual(res["creature_cards_exiled"], 2)
        self.assertEqual(state.life["p2"], 38)
        self.assertEqual(state.life["p3"], 38)
        self.assertEqual(state.life["p4"], 38)
        self.assertEqual(state.life["p1"], 40)

    def test_p2_wire_sa_09_starfleet_communicator_x_calculated_once(self) -> None:
        state = _State()
        state.cards["atk"] = _Card("atk", "atk", "Kirk", "p1", "p1", "battlefield", "Creature — Human")
        state.cards["ally1"] = _Card("ally1", "ally1", "Spock", "p1", "p1", "battlefield", "Creature — Vulcan")
        state.cards["ally2"] = _Card("ally2", "ally2", "McCoy", "p1", "p1", "battlefield", "Creature — Human")
        state.cards["comm_atk"] = _Card(
            "comm_atk", "comm_atk", "Comm 0", "p1", "p1", "battlefield", "Artifact — Communicator Equipment", attached_to="atk"
        )
        state.cards["comm_1"] = _Card(
            "comm_1", "comm_1", "Comm 1", "p1", "p1", "battlefield", "Artifact — Communicator Equipment", attached_to="ally1"
        )
        state.cards["comm_2"] = _Card(
            "comm_2", "comm_2", "Comm 2", "p1", "p1", "battlefield", "Artifact — Communicator Equipment", attached_to="ally2"
        )
        state.cards["land1"] = _Card("land1", "land1", "Island", "p1", "p1", "hand", "Basic Land — Island")
        state.cards["land2"] = _Card("land2", "land2", "Forest", "p1", "p1", "library", "Basic Land — Forest")
        state.cards["d2"] = _Card("d2", "d2", "Spell", "p1", "p1", "library", "Instant")
        state.libraries["p1"] = ["land2", "d2"]

        self.assertEqual(count_other_communicator_creatures(state, controller="p1", attacking_creature_id="atk"), 2)
        res = resolve_starfleet_communicator_attack(
            state,
            controller="p1",
            attacking_creature_id="atk",
            chosen_land_ids=["land1", "land2"],
        )
        self.assertEqual(res["x_calculated_once"], 2)
        self.assertEqual(res["drawn_ids"], ("land2", "d2"))
        self.assertEqual(res["placed_land_ids"], ("land1", "land2"))
        self.assertTrue(state.cards["land1"].tapped)
        self.assertTrue(state.cards["land2"].tapped)

    def test_p2_wire_sa_09_tpring_fight_and_delayed_draw(self) -> None:
        state = _State()
        state.cards["tpring"] = _Card("tpring", "tpring", "T'Pring", "p1", "p1", "battlefield", "Legendary Creature — Vulcan", 3, 3)
        state.cards["own"] = _Card("own", "own", "Ally", "p1", "p1", "battlefield", "Creature — Vulcan", 2, 2)
        state.cards["opp"] = _Card("opp", "opp", "Foe", "p2", "p2", "battlefield", "Creature — Klingon", 3, 2)
        state.cards["draw1"] = _Card("draw1", "draw1", "Logic", "p1", "p1", "library", "Instant")
        state.libraries["p1"] = ["draw1"]

        with self.assertRaises(ValueError):
            resolve_tpring_fight(
                state,
                source_id="tpring",
                controller="p1",
                own_creature_id="tpring",
                opponent_creature_id="opp",
                choose_to_fight=True,
                turn_number=1,
            )

        binding = resolve_tpring_fight(
            state,
            source_id="tpring",
            controller="p1",
            own_creature_id="own",
            opponent_creature_id="opp",
            choose_to_fight=True,
            turn_number=1,
        )
        self.assertIsNotNone(binding)
        self.assertEqual(state.cards["own"].damage_marked, 3)
        self.assertEqual(state.cards["opp"].damage_marked, 2)
        self.assertEqual(resolve_tpring_delayed_die_draw(state, died_logical_id="own", turn_number=2), 0)
        self.assertEqual(resolve_tpring_delayed_die_draw(state, died_logical_id="own", turn_number=1), 1)
        self.assertEqual(state.cards["draw1"].zone, "hand")

    def test_p2_wire_sa_09_best_of_both_worlds_all_four_rulings(self) -> None:
        # Ruling 4: Dryad Arbor preserves Forest and Land, loses Dryad, gains Artifact Borg.
        self.assertEqual(
            apply_assimilate_type_change("Land Creature — Forest Dryad"),
            "Artifact Land Creature — Forest Borg",
        )
        state = _State()
        state.cards["arbor"] = _Card(
            "arbor", "obj-a1", "Dryad Arbor", "p2", "p2", "battlefield", "Land Creature — Forest Dryad"
        )
        state.cards["bear"] = _Card(
            "bear", "obj-b1", "Grizzly Bears", "p3", "p3", "battlefield", "Creature — Bear"
        )
        state.cards["aura"] = _Card(
            "aura", "obj-au1", "Rancor", "p2", "p2", "battlefield", "Enchantment — Aura", attached_to="arbor"
        )
        state.cards["equip"] = _Card(
            "equip", "obj-eq1", "Sword", "p1", "p1", "battlefield", "Artifact — Equipment", attached_to="arbor"
        )

        # Ruling 1: Multiple assimilated creatures (e.g., copied chapter I).
        t1 = resolve_best_of_both_worlds_chapter_1(
            state, saga_id="saga1", controller="p1", target_creature_id="arbor"
        )
        t2 = resolve_best_of_both_worlds_chapter_1(
            state, saga_id="saga1", controller="p1", target_creature_id="bear"
        )
        self.assertEqual(t1, "Artifact Land Creature — Forest Borg")
        self.assertEqual(t2, "Artifact Creature — Borg")
        self.assertEqual(state.cards["arbor"].counters.get("+1/+1"), 1)

        # Ruling 3: Even if no longer a Borg, no longer a creature, or no longer controlled by p1.
        state.cards["arbor"].type_line = "Enchantment"
        state.cards["arbor"].controller = "p4"

        res = resolve_best_of_both_worlds_chapter_3(state, saga_id="saga1")
        self.assertEqual(set(res["exiled_ids"]), {"arbor", "bear"})
        self.assertEqual(set(res["returned_ids"]), {"arbor", "bear"})
        # Ruling 2: Auras go to graveyard, Equipment stays unattached, counters cleared, new logical object IDs.
        self.assertEqual(state.cards["aura"].zone, "graveyard")
        self.assertIsNone(state.cards["aura"].attached_to)
        self.assertEqual(state.cards["equip"].zone, "battlefield")
        self.assertIsNone(state.cards["equip"].attached_to)
        self.assertEqual(state.cards["arbor"].counters, {})
        self.assertEqual(state.cards["arbor"].controller, "p2")
        self.assertEqual(state.cards["bear"].controller, "p3")
        self.assertNotEqual(state.cards["arbor"].logical_object_id, "obj-a1")
        self.assertNotEqual(state.cards["bear"].logical_object_id, "obj-b1")

    def test_p2_wire_sa_09_borg_queen_exile_and_dryad_arbor_ruling(self) -> None:
        state = _State()
        state.cards["s1"] = _Card("s1", "s1", "Opt", "p2", "p2", "library", "Instant")
        state.cards["s2"] = _Card("s2", "s2", "Sol Ring", "p2", "p2", "library", "Artifact")
        state.cards["arbor"] = _Card("arbor", "arbor", "Dryad Arbor", "p2", "p2", "library", "Land Creature — Forest Dryad")
        state.cards["tail"] = _Card("tail", "tail", "Plains", "p2", "p2", "library", "Basic Land — Plains")
        state.libraries["p2"] = ["s1", "s2", "arbor", "tail"]

        res = resolve_borg_queen_trigger(state, controller="p1", target_opponent="p2", rng=random.Random(42))
        self.assertEqual(res["assimilated_id"], "arbor")
        self.assertEqual(res["assimilated_type_line"], "Artifact Land Creature — Forest Borg")
        self.assertEqual(state.cards["arbor"].controller, "p1")
        self.assertEqual(state.cards["arbor"].zone, "battlefield")
        self.assertEqual(state.cards["arbor"].counters.get("+1/+1"), 1)
        self.assertEqual(set(res["bottomed_ids"]), {"s1", "s2"})
        self.assertEqual(state.libraries["p2"][0], "tail")

    def test_p2_wire_sa_09_guardian_of_forever_delayed_return(self) -> None:
        state = _State()
        state.cards["g"] = _Card("g", "g", "Guardian", "p1", "p1", "battlefield", "Legendary Artifact Creature — Construct")
        state.cards["tok"] = _Card("tok", "tok", "Soldier", "p1", "p1", "battlefield", "Creature — Soldier", is_token=True)
        state.cards["real"] = _Card("real", "obj-r1", "Mulldrifter", "p2", "p1", "battlefield", "Creature — Elemental")

        with self.assertRaises(ValueError):
            activate_guardian_of_forever(state, source_id="g", controller="p1", sacrificed_creature_id="g")
        with self.assertRaises(ValueError):
            activate_guardian_of_forever(state, source_id="g", controller="p1", sacrificed_creature_id="tok")

        binding = activate_guardian_of_forever(state, source_id="g", controller="p1", sacrificed_creature_id="real")
        self.assertEqual(state.cards["real"].zone, "graveyard")
        self.assertTrue(resolve_guardian_of_forever_delayed_return(state, binding=binding))
        self.assertEqual(state.cards["real"].zone, "battlefield")
        self.assertEqual(state.cards["real"].controller, "p2")
        self.assertNotEqual(state.cards["real"].logical_object_id, "obj-r1")


if __name__ == "__main__":
    unittest.main()
