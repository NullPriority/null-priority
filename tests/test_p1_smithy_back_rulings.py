"""Official Scryfall ruling & mana-provenance tests for Barracks of the Thousand
(back face of Thousand Moons Smithy // Barracks of the Thousand).

Official Scryfall rulings (oracle_id=32af5f7b-a970-484a-9aff-226749551d32, 2023-11-10):
1. The power and toughness of the Gnome Soldier token will change as the number of
   artifacts and/or creatures you control changes.
2. An artifact creature you control counts only once towards the Gnome Soldier's
   power and toughness.
3. The Gnome Soldier's ability will count the Gnome Soldier itself, so it will be
   at least 1/1.
4. Barracks of the Thousand's triggered ability will resolve before the spell that
   caused it to trigger.
"""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.mana_spend_rules import BarracksGnomeTriggerMana
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.rules.casting.mana_spend_triggers import spent_mana_cast_triggers
from quorune.mana_provenance import PlanningManaPool, add_mana
from quorune.projection import _public_mana_detail
from quorune.rules.mana_pool_payment import ManaPoolAllocation, PoolManaUnit
from quorune.rules.spell_cast_events import SpellCastEvent
from quorune.rules.thousand_moons_smithy import (
    BACK_FACE,
    BARRACKS_CAST_TRIGGER_TEXT,
    CAPABILITY_BACK,
    CAPABILITY_FRONT,
    FRONT_FACE,
    GNOME_TOKEN_NAME,
    GNOME_TOKEN_ORACLE_TEXT,
    GNOME_TOKEN_TYPE_LINE,
    compile_barracks_back_face,
    count_artifacts_and_or_creatures,
    create_gnome_soldier_token,
    gnome_soldier_power_toughness,
    is_barracks_of_the_thousand,
    refresh_gnome_soldier_tokens,
)
from quorune.util import normalize_mana_bundle
from common import resolve_pinned_card_db


ROOT = Path(__file__).resolve().parents[1]
PINNED_DB = resolve_pinned_card_db()
FRAGMENT_PATH = ROOT / "tests" / "fixtures" / "cap-fragments" / "P1_smithy_back_capabilities.json"
SMITHY_NAME = "Thousand Moons Smithy // Barracks of the Thousand"


def _strip_cap_and_dependents(raw: dict, cap_id: str) -> dict:
    removed = {cap_id}
    changed = True
    while changed:
        changed = False
        for entry in raw["capabilities"]:
            if entry["id"] not in removed and removed.intersection(entry.get("dependencies", ())):
                removed.add(entry["id"])
                changed = True
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] not in removed]
    return raw


def _registry_with_smithy_back_fragment() -> CapabilityRegistry:
    raw_base = read_capability_registry_document(ROOT / "quorune" / "rules" / "capability-registry.json")
    raw_frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    existing_ids = {entry["id"] for entry in raw_base["capabilities"]}
    extra = [entry for entry in raw_frag["capabilities"] if entry["id"] not in existing_ids]
    raw_base["capabilities"] = [*raw_base["capabilities"], *extra]
    reg = CapabilityRegistry(raw_base)
    # Simulate promoted evidence index so compilation checks the full capability closure
    # without modifying capability-registry.json or capability-evidence.json.
    reg._evidence_fingerprint = load_default_capability_registry().evidence_fingerprint
    return reg


def _make_cast_event(
    card: CardInstance,
    *,
    controller: str,
    types: tuple[str, ...],
    subtypes: tuple[str, ...] = (),
) -> SpellCastEvent:
    return SpellCastEvent(
        object_id=card.object_id,
        logical_object_id=card.logical_object_id,
        card_ref=card.ref,
        stack_ref="S:TEST",
        controller=controller,
        origin="hand",
        types=types,
        subtypes=subtypes,
        colors=(),
        schema_version=6,
        mana_value=2,
        owner=controller,
        active_player=controller,
        caster_spell_number=1,
        kicked=False,
        has_x_cost=False,
        has_adventure=False,
        keywords=(),
        phase="precombat_main",
        targets=(),
        creature_target_controllers=(),
    )


class BarracksBackRulingsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(str(PINNED_DB))
        cls.pinned_db = cls.db
        cls.default_registry = load_default_capability_registry()
        cls.registry = cls.default_registry
        cls.promoted_registry = _registry_with_smithy_back_fragment()
        cls.deck = DeckDefinition(
            "SmithyBackRulings",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 59),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def _place_barracks(
        self,
        engine,
        *,
        seat: str = "A",
        ref: str = "BRK",
        tapped: bool = False,
    ) -> CardInstance:
        card = self.add(engine, SMITHY_NAME, seat=seat, zone="battlefield", ref=ref)
        card.tapped = tapped
        card.active_face = BACK_FACE
        card.acquired_control_turn_count = -1
        return card

    def _place_card(
        self,
        engine,
        name: str,
        *,
        seat: str = "A",
        zone: str = "hand",
        ref: str,
        tapped: bool = False,
        phased_out: bool = False,
    ) -> CardInstance:
        card = self.add(engine, name, seat=seat, zone=zone, ref=ref)
        card.tapped = tapped
        card.phased_out = phased_out
        card.acquired_control_turn_count = -1
        return card

    def _activate_barracks_mana(self, game, barracks: CardInstance) -> None:
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        matching = [row for row in rows if row["id"].startswith(f"activate:{barracks.ref}:")]
        self.assertEqual(len(matching), 1, f"Expected one mana activation for {barracks.ref}: {matching}")
        result = game.act("pilot:A", {"action_id": matching[0]["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)

    def _gnome_tokens(self, engine, seat: str = "A") -> list[CardInstance]:
        return [
            card
            for card in engine.state.cards.values()
            if card.zone == "battlefield"
            and card.controller == seat
            and card.is_token
            and card.printed_name == GNOME_TOKEN_NAME
        ]

    # ------------------------------------------------------------------
    # Compiler hook & fail-closed capability gate
    # ------------------------------------------------------------------

    def test_compiler_hook_exact_with_promoted_capability_fragment(self):
        rec = self.pinned_db.lookup(SMITHY_NAME, fuzzy=False)
        self.assertIsNotNone(rec)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                ir = compile_oracle_card(
                    rec,
                    capability_registry=self.promoted_registry,
                    capability_profile=profile,
                )
                self.assertEqual(ir.status, "exact", ir.material_residuals)
                front, back = ir.faces
                self.assertEqual(front.face_name, FRONT_FACE)
                self.assertEqual(front.residuals, ())
                self.assertIn(CAPABILITY_FRONT, front.nodes[0].capability_dependencies)
                self.assertEqual(back.face_name, BACK_FACE)
                self.assertEqual(back.residuals, ())
                self.assertEqual(len(back.nodes), 2)
                self.assertEqual(back.nodes[0].kind, "mana_ability")
                self.assertTrue(back.nodes[0].exact)
                trigger = back.nodes[1]
                self.assertEqual(trigger.kind, "triggered_ability")
                self.assertEqual(trigger.event, "spell.cast")
                self.assertTrue(trigger.lowerable)
                self.assertTrue(trigger.exact)
                self.assertEqual(trigger.template_id, "barracks-of-the-thousand-mana-cast-gnome-v1")
                self.assertIn(CAPABILITY_BACK, trigger.capability_dependencies)
                self.assertEqual(trigger.residual_ids, ())
                # Direct invocation of p2_face_registry-ready hook matches cleanly
                recompiled = compile_barracks_back_face(
                    back,
                    material_line_for=lambda text: text,
                    capability_registry=self.promoted_registry,
                    capability_profile=profile,
                )
                self.assertTrue(recompiled.nodes[1].exact)
                self.assertEqual(recompiled.nodes[1].text, BARRACKS_CAST_TRIGGER_TEXT)

    def test_unpromoted_registry_gates_back_face_fail_closed(self):
        rec = self.pinned_db.lookup(SMITHY_NAME, fuzzy=False)
        raw = read_capability_registry_document(ROOT / "quorune" / "rules" / "capability-registry.json")
        stripped = CapabilityRegistry(_strip_cap_and_dependents(raw, CAPABILITY_BACK), _owns_document=True)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        ir = compile_oracle_card(
            rec,
            capability_registry=stripped,
            capability_profile="commander_duel",
        )
        back = ir.faces[1]
        self.assertEqual(back.face_name, BACK_FACE)
        trigger = back.nodes[1]
        self.assertEqual(trigger.event, "spell.cast")
        self.assertTrue(trigger.lowerable)
        self.assertFalse(trigger.exact)
        self.assertIn(CAPABILITY_BACK, trigger.capability_dependencies)
        self.assertTrue(trigger.residual_ids)
        self.assertTrue(any(CAPABILITY_BACK in b for r in back.residuals for b in r.blockers))

    # ------------------------------------------------------------------
    # Official Scryfall Rulings (2023-11-10)
    # ------------------------------------------------------------------

    def test_ruling_1_pt_changes_as_artifacts_and_creatures_change(self):
        game = self.session(20261901)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            self._place_barracks(engine, ref="R1_BRK")
            created = create_gnome_soldier_token(engine, "A", reason=BACK_FACE)
            token = next(c for c in engine.state.cards.values() if c.ref == created[0])
            # Barracks (artifact land) + Gnome Soldier (artifact creature) = 2
            self.assertEqual(gnome_soldier_power_toughness(engine, token), (2, 2))
            self.assertEqual(str(engine._effective_card_data(token)["power"]), "2")
            self.assertEqual(str(engine._effective_card_data(token)["toughness"]), "2")

            bear = self._place_card(engine, "Grizzly Bears", zone="battlefield", ref="R1_BEAR")
            sol = self._place_card(engine, "Sol Ring", zone="battlefield", ref="R1_SOL")
            self._place_card(engine, "Plains", zone="battlefield", ref="R1_LAND")
            self._place_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="R1_OPP")
            self._place_card(engine, "Sol Ring", zone="battlefield", ref="R1_PHASED", phased_out=True)
            refresh_gnome_soldier_tokens(engine, "A")
            # Barracks + Gnome + Bear + Sol Ring = 4 (land, opponent, phased-out ignored)
            self.assertEqual(gnome_soldier_power_toughness(engine, token), (4, 4))
            self.assertEqual(str(engine._effective_card_data(token)["power"]), "4")

            # Remove Bear and Sol Ring -> shrinks back to 2/2
            bear.zone = "graveyard"
            sol.zone = "graveyard"
            refresh_gnome_soldier_tokens(engine, "A")
            self.assertEqual(gnome_soldier_power_toughness(engine, token), (2, 2))
            self.assertEqual(str(engine._effective_card_data(token)["toughness"]), "2")
        finally:
            engine.card_db = orig_db

    def test_ruling_2_artifact_creature_counts_only_once(self):
        game = self.session(20261902)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            self._place_barracks(engine, ref="R2_BRK")
            self._place_card(engine, "Ornithopter", zone="battlefield", ref="R2_ORN")
            created = create_gnome_soldier_token(engine, "A", reason=BACK_FACE)
            token = next(c for c in engine.state.cards.values() if c.ref == created[0])
            # Barracks (1) + Ornithopter artifact creature (1, NOT 2) + Gnome Soldier artifact creature (1, NOT 2) = 3
            self.assertEqual(count_artifacts_and_or_creatures(engine, "A"), 3)
            self.assertEqual(gnome_soldier_power_toughness(engine, token), (3, 3))
            self.assertEqual(str(engine._effective_card_data(token)["power"]), "3")
        finally:
            engine.card_db = orig_db

    def test_ruling_3_gnome_soldier_counts_itself_minimum_1_1(self):
        game = self.session(20261903)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            # No other artifacts or creatures controlled by A at all!
            created = create_gnome_soldier_token(engine, "A", reason=BACK_FACE)
            token = next(c for c in engine.state.cards.values() if c.ref == created[0])
            self.assertEqual(count_artifacts_and_or_creatures(engine, "A"), 1)
            self.assertEqual(gnome_soldier_power_toughness(engine, token), (1, 1))
            data = engine._effective_card_data(token)
            self.assertEqual(str(data["power"]), "1")
            self.assertEqual(str(data["toughness"]), "1")
            self.assertEqual(data["type_line"], GNOME_TOKEN_TYPE_LINE)
            self.assertEqual(list(data["colors"]), ["W"])
            self.assertEqual(data["oracle_text"], GNOME_TOKEN_ORACLE_TEXT)
        finally:
            engine.card_db = orig_db

    def test_ruling_4_trigger_resolves_before_cast_spell_and_updates_after_entry(self):
        game = self.session(20261904)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            barracks = self._place_barracks(engine, ref="R4_BRK")
            myr = self._place_card(engine, "Gold Myr", zone="hand", ref="R4_MYR")
            self.prepare(game, mana={"C": 1})
            self.checkpoint(game)

            self._activate_barracks_mana(game, barracks)
            self.assertEqual(game.state.players["A"].mana_pool.get("W", 0), 1)
            self.assertFalse(game.state.stack)

            self.cast(game, "A", myr)
            self.assertEqual(game.state.players["A"].mana_pool.get("W", 0), 0)
            # Stack MUST have [Gold Myr (bottom), Barracks trigger (top)]
            self.assertEqual(len(game.state.stack), 2)
            self.assertEqual(game.state.stack[0].kind, "spell")
            self.assertEqual(game.state.stack[1].kind, "triggered_ability")
            self.assertEqual(game.state.stack[1].source_object_id, barracks.object_id)

            # First resolution: Barracks trigger resolves BEFORE Gold Myr!
            self.resolve_top(game)
            self.assertEqual(game.state.cards[myr.object_id].zone, "stack")
            tokens = self._gnome_tokens(engine, "A")
            self.assertEqual(len(tokens), 1)
            # Gold Myr is still on the stack -> Barracks + Gnome Soldier = 2/2
            self.assertEqual(gnome_soldier_power_toughness(engine, tokens[0]), (2, 2))
            self.assertEqual(str(engine._effective_card_data(tokens[0])["power"]), "2")

            # Second resolution: Gold Myr enters the battlefield -> count becomes 3/3!
            self.resolve_top(game)
            self.assertEqual(game.state.cards[myr.object_id].zone, "battlefield")
            refresh_gnome_soldier_tokens(engine, "A")
            self.assertEqual(gnome_soldier_power_toughness(engine, tokens[0]), (3, 3))
            self.assertEqual(str(engine._effective_card_data(tokens[0])["power"]), "3")
        finally:
            engine.card_db = orig_db

    # ------------------------------------------------------------------
    # End-to-end mana provenance positive & negative cases
    # ------------------------------------------------------------------

    def test_artifact_spell_with_barracks_mana_triggers_and_creates_gnome_soldier(self):
        game = self.session(20261905)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            barracks = self._place_barracks(engine, ref="ART_BRK")
            sol_ring = self._place_card(engine, "Sol Ring", zone="hand", ref="ART_SOL")
            self.prepare(game)
            self.checkpoint(game)

            self._activate_barracks_mana(game, barracks)
            self.cast(game, "A", sol_ring)
            triggers = [item for item in game.state.stack if item.kind == "triggered_ability"]
            self.assertEqual(len(triggers), 1)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(game.state.cards[sol_ring.object_id].zone, "battlefield")
            tokens = self._gnome_tokens(engine, "A")
            self.assertEqual(len(tokens), 1)
            # Barracks + Gnome Soldier + Sol Ring = 3
            self.assertEqual(gnome_soldier_power_toughness(engine, tokens[0]), (3, 3))
        finally:
            engine.card_db = orig_db

    def test_creature_spell_with_barracks_mana_triggers_and_creates_gnome_soldier(self):
        game = self.session(20261906)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            barracks = self._place_barracks(engine, ref="CR_BRK")
            isamaru = self._place_card(engine, "Isamaru, Hound of Konda", zone="hand", ref="CR_ISA")
            self.prepare(game)
            self.checkpoint(game)

            self._activate_barracks_mana(game, barracks)
            self.cast(game, "A", isamaru)
            triggers = [item for item in game.state.stack if item.kind == "triggered_ability"]
            self.assertEqual(len(triggers), 1)
            self.assertIsNone(self.resolve(game))
            tokens = self._gnome_tokens(engine, "A")
            self.assertEqual(len(tokens), 1)
            self.assertEqual(gnome_soldier_power_toughness(engine, tokens[0]), (3, 3))
        finally:
            engine.card_db = orig_db

    def test_artifact_creature_spell_triggers_only_once(self):
        game = self.session(20261907)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            barracks = self._place_barracks(engine, ref="AC_BRK")
            myr = self._place_card(engine, "Gold Myr", zone="hand", ref="AC_MYR")
            self.prepare(game, mana={"C": 1})
            self.checkpoint(game)

            self._activate_barracks_mana(game, barracks)
            self.cast(game, "A", myr)
            triggers = [item for item in game.state.stack if item.kind == "triggered_ability"]
            self.assertEqual(len(triggers), 1)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(len(self._gnome_tokens(engine, "A")), 1)
            self.assertEqual(count_artifacts_and_or_creatures(engine, "A"), 3)
        finally:
            engine.card_db = orig_db

    def test_auto_tap_barracks_triggers_on_artifact_spell(self):
        game = self.session(20261908)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            barracks = self._place_barracks(engine, ref="AUTO_BRK")
            sol_ring = self._place_card(engine, "Sol Ring", zone="hand", ref="AUTO_SOL")
            self.prepare(game)
            self.checkpoint(game)

            # No mana in pool — casting Sol Ring auto-taps Barracks!
            self.cast(game, "A", sol_ring)
            self.assertTrue(barracks.tapped)
            triggers = [item for item in game.state.stack if item.kind == "triggered_ability"]
            self.assertEqual(len(triggers), 1)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(len(self._gnome_tokens(engine, "A")), 1)
        finally:
            engine.card_db = orig_db

    def test_non_artifact_non_creature_spell_does_not_trigger(self):
        game = self.session(20261909)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            barracks = self._place_barracks(engine, ref="NON_BRK")
            swords = self._place_card(engine, "Swords to Plowshares", zone="hand", ref="NON_STP")
            opp_bear = self._place_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="NON_OPP")
            self.prepare(game)
            self.checkpoint(game)

            self._activate_barracks_mana(game, barracks)
            self.cast_for(game, "A", swords, [opp_bear.ref])
            self.assertEqual(game.state.players["A"].mana_pool.get("W", 0), 0)
            triggers = [item for item in game.state.stack if item.kind == "triggered_ability"]
            self.assertEqual(triggers, [])
            self.assertIsNone(self.resolve(game))
            self.assertEqual(self._gnome_tokens(engine, "A"), [])
        finally:
            engine.card_db = orig_db

    def test_mana_from_other_land_does_not_trigger(self):
        game = self.session(20261910)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            self._place_barracks(engine, ref="OTH_BRK")
            plains = self._place_card(engine, "Plains", zone="battlefield", ref="OTH_PL")
            isamaru = self._place_card(engine, "Isamaru, Hound of Konda", zone="hand", ref="OTH_ISA")
            self.prepare(game)
            self.checkpoint(game)

            rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            action, = [row for row in rows if row["id"].startswith(f"activate:{plains.ref}:")]
            res = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
            self.assertTrue(res.ok, res.summary)

            self.cast(game, "A", isamaru)
            triggers = [item for item in game.state.stack if item.kind == "triggered_ability"]
            self.assertEqual(triggers, [])
            self.assertIsNone(self.resolve(game))
            self.assertEqual(self._gnome_tokens(engine, "A"), [])
        finally:
            engine.card_db = orig_db

    def test_departed_flickered_transformed_or_phased_out_barracks_does_not_trigger(self):
        for case in ("destroyed", "flickered", "transformed", "phased_out"):
            with self.subTest(case=case):
                game = self.session(20261920 + hash(case) % 100)
                engine = game.engine
                orig_db = engine.card_db
                engine.card_db = self.pinned_db
                try:
                    barracks = self._place_barracks(engine, ref=f"DEP_{case}")
                    spell = self._place_card(engine, "Sol Ring", zone="hand", ref=f"DEP_SOL_{case}")
                    rider = BarracksGnomeTriggerMana("A", barracks.object_id, barracks.logical_object_id)
                    unit = PoolManaUnit("W", restriction=rider.encode())
                    payment = ManaPoolAllocation(((unit, 1),))
                    event = _make_cast_event(spell, controller="A", types=("artifact",))

                    # Sanity: triggers when intact on battlefield
                    self.assertEqual(len(spent_mana_cast_triggers(engine, event, (payment,))), 1)

                    if case == "destroyed":
                        barracks.zone = "graveyard"
                    elif case == "flickered":
                        barracks.zone_change_counter += 1
                    elif case == "transformed":
                        barracks.active_face = FRONT_FACE
                    elif case == "phased_out":
                        barracks.phased_out = True

                    if case != "flickered":
                        self.assertFalse(is_barracks_of_the_thousand(barracks, host=engine))
                    self.assertEqual(spent_mana_cast_triggers(engine, event, (payment,)), [])
                finally:
                    engine.card_db = orig_db

    def test_multiple_mana_from_same_barracks_triggers_once_two_barracks_triggers_twice(self):
        game = self.session(20261930)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            b1 = self._place_barracks(engine, ref="MUL_B1")
            b2 = self._place_barracks(engine, ref="MUL_B2")
            spell = self._place_card(engine, "Grizzly Bears", zone="hand", ref="MUL_BEAR")
            r1 = BarracksGnomeTriggerMana("A", b1.object_id, b1.logical_object_id).encode()
            r2 = BarracksGnomeTriggerMana("A", b2.object_id, b2.logical_object_id).encode()
            event = _make_cast_event(spell, controller="A", types=("creature",), subtypes=("bear",))

            # 2 mana from the SAME Barracks -> 1 trigger
            same_source = ManaPoolAllocation(((PoolManaUnit("W", restriction=r1), 2),))
            self.assertEqual(len(spent_mana_cast_triggers(engine, event, (same_source,))), 1)

            # 1 mana from b1 + 1 mana from b2 -> 2 triggers
            two_sources = ManaPoolAllocation(
                ((PoolManaUnit("W", restriction=r1), 1), (PoolManaUnit("W", restriction=r2), 1))
            )
            triggers = spent_mana_cast_triggers(engine, event, (two_sources,))
            self.assertEqual(len(triggers), 2)
            self.assertEqual(
                {t.source_object_id for t in triggers},
                {b1.object_id, b2.object_id},
            )
        finally:
            engine.card_db = orig_db

    def test_control_change_and_opponent_cast_do_not_trigger(self):
        game = self.session(20261931)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            barracks = self._place_barracks(engine, seat="A", ref="MP_BRK")
            spell_b = self._place_card(engine, "Sol Ring", seat="B", zone="hand", ref="MP_SOL_B")
            spell_a = self._place_card(engine, "Sol Ring", seat="A", zone="hand", ref="MP_SOL_A")
            rider = BarracksGnomeTriggerMana("A", barracks.object_id, barracks.logical_object_id).encode()
            payment = ManaPoolAllocation(((PoolManaUnit("W", restriction=rider), 1),))

            # Opponent casts using A's rider -> does not trigger
            ev_opp = _make_cast_event(spell_b, controller="B", types=("artifact",))
            self.assertEqual(spent_mana_cast_triggers(engine, ev_opp, (payment,)), [])

            # Control of Barracks moves to B before A casts -> does not trigger
            barracks.controller = "B"
            ev_a = _make_cast_event(spell_a, controller="A", types=("artifact",))
            self.assertEqual(spent_mana_cast_triggers(engine, ev_a, (payment,)), [])
        finally:
            engine.card_db = orig_db

    def test_public_mana_detail_sanitizes_barracks_provenance_label(self):
        encoded = BarracksGnomeTriggerMana("A", "SECRET-OID-BRK", "SECRET-LOG-BRK").encode()
        pool = PlanningManaPool(normalize_mana_bundle(None), {})
        add_mana(
            pool,
            {"W": 1},
            restriction=encoded,
            source_ref="SECRET-SRC",
            producer_identity=("SECRET-OID", "SECRET-LOG"),
        )
        detail = _public_mana_detail(pool)
        self.assertEqual(len(detail), 1)
        label = detail[0]["restriction_label"]
        self.assertEqual(label, "Gnome Soldier token on artifact or creature cast")
        for forbidden in ("SECRET-OID", "SECRET-LOG", "SECRET-SRC", "mana-cast-", "|", "[", "]"):
            self.assertNotIn(forbidden, label)

    def test_barracks_mana_cast_trigger_replay_deterministic(self):
        game = self.session(20261940)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            barracks = self._place_barracks(engine, ref="REP_BRK")
            sol_ring = self._place_card(engine, "Sol Ring", zone="hand", ref="REP_SOL")
            self.prepare(game)
            self.checkpoint(game)
            self._activate_barracks_mana(game, barracks)
            self.cast(game, "A", sol_ring)
            mid_hash = authoritative_state_hash(game.state)
            replayed_mid = self.replay(game, load=True)
            self.assertEqual(authoritative_state_hash(replayed_mid.state), mid_hash)
            self.assertIsNone(self.resolve(replayed_mid))
            self.assertEqual(len(self._gnome_tokens(replayed_mid.engine, "A")), 1)
            end_hash = authoritative_state_hash(replayed_mid.state)
            replayed_end = self.replay(replayed_mid, load=True)
            self.assertEqual(authoritative_state_hash(replayed_end.state), end_hash)
        finally:
            engine.card_db = orig_db


if __name__ == "__main__":
    unittest.main()
