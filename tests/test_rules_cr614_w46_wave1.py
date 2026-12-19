"""Wave 4/6 promotion tests for CR 201.2, 202.2f, 202.3b, 205, 208, 209.1, and 802."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT, make_rules_fixture_session
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from scripts.build_test_database import build_fixture_database
from quorune.carddb_characteristics import (
    copiable_card_characteristics,
    different_rules_names,
    same_rules_name,
)
from quorune.characteristic_evaluation import (
    LiveCharacteristics,
    evaluate_card_characteristics,
    type_parts,
)
from quorune.continuous_effect_model import ContinuousEffect, ContinuousOperation, Layer
from quorune.engine import TURN_STEPS
from quorune.errors import GameRuleError
from quorune.model import CardInstance, CombatState, StackItem, TurnEntry
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.banding import prepare_attack_bands
from quorune.rules.different_name_graveyard_return import different_from
from quorune.rules.face_characteristic_values import current_face_mana_value
from quorune.type_subtype_vocabulary import CARD_SUPERTYPES, correlated_subtypes


def _card(
    object_id: str,
    *,
    name: str = "Probe",
    owner: str = "A",
    controller: str | None = None,
    zone: str = "battlefield",
    ref: str | None = None,
    counters: dict[str, int] | None = None,
    annotations: dict | None = None,
    temporary_keywords: list[str] | None = None,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=ref or object_id,
        oracle_id=object_id,
        printed_name=name,
        owner=owner,
        controller=owner if controller is None else controller,
        zone=zone,
        counters=dict(counters or {}),
        annotations=dict(annotations or {}),
        temporary_keywords=list(temporary_keywords or []),
    )


def _base(
    name: str = "Probe",
    type_line: str = "Creature — Human",
    *,
    colors: list[str] | None = None,
    mana_cost: str = "{1}{W}",
    mana_value: float = 2.0,
    power: str | None = "2",
    toughness: str | None = "2",
    loyalty: str | None = None,
    keywords: list[str] | None = None,
) -> dict:
    data = {
        "name": name,
        "type_line": type_line,
        "mana_cost": mana_cost,
        "mana_value": mana_value,
        "oracle_text": "",
        "colors": list(colors or []),
        "keywords": list(keywords or []),
        "power": power,
        "toughness": toughness,
        "ability_fragments": [],
        "activated_abilities": [],
    }
    if loyalty is not None:
        data["loyalty"] = loyalty
    return data


def _eff(eid: str, layer: Layer, sublayer: str, ts: int, *ops: ContinuousOperation) -> ContinuousEffect:
    return ContinuousEffect(eid, f"src:{eid}", layer, sublayer, ts, operations=ops)


class RulesCr201NameComparisonTests(unittest.TestCase):
    def test_cr201_2a_same_rules_name_overlap_and_nameless(self):
        # Positive: exact match and shared name with additional names
        self.assertTrue(same_rules_name(("Opt",), ("Opt",)))
        self.assertTrue(same_rules_name(("Fire", "Ice"), ("Ice", "Spite")))
        self.assertTrue(same_rules_name(("A", "B"), ("A", "C"), ("A",)))
        # Negative: disjoint names or no single name common to entire group
        self.assertFalse(same_rules_name(("Opt",), ("Shock",)))
        self.assertFalse(same_rules_name(("A", "B"), ("B", "C"), ("C",)))
        # Interaction: nameless objects never share a name, even with another nameless object
        self.assertFalse(same_rules_name((), ()))
        self.assertFalse(same_rules_name((), ("Opt",)))
        self.assertFalse(same_rules_name(("Opt",), ()))
        self.assertFalse(same_rules_name(("   ",), ("   ",)))

    def test_cr201_2b_different_rules_names_group_and_nameless(self):
        # Positive: distinct names and empty/singleton group
        self.assertTrue(different_rules_names(("Opt",), ("Shock",), ("Brainstorm",)))
        self.assertTrue(different_rules_names(("Opt",)))
        self.assertTrue(different_rules_names())
        # Negative: any shared alias fails
        self.assertFalse(different_rules_names(("Opt",), ("Opt",)))
        self.assertFalse(different_rules_names(("Fire", "Ice"), ("Ice",)))
        # Interaction: any nameless member prevents the group from having different names
        self.assertFalse(different_rules_names((), ("Opt",)))
        self.assertFalse(different_rules_names(("Opt",), ()))
        self.assertFalse(different_rules_names((), ()))

    def test_cr201_2c_different_from_is_directional_with_nameless(self):
        # Positive: named object with no shared name differs from named and nameless comparators
        self.assertTrue(different_from(("Demon",), [("Angel",), ("Dragon",)]))
        self.assertTrue(different_from(("Demon",), [()]))
        self.assertTrue(different_from(("Demon",), [("Angel",), ()]))
        # Negative: shared name fails
        self.assertFalse(different_from(("Fire", "Ice"), [("Angel",), ("Ice",)]))
        # Interaction: nameless first object never has a different name than any other object(s)
        self.assertFalse(different_from((), [("Demon",)]))
        self.assertFalse(different_from((), [()]))
        self.assertFalse(different_from(("   ",), [("Demon",)]))


class RulesCr202And205CharacteristicTests(unittest.TestCase):
    def test_cr202_2f_color_layers_replace_add_remove_and_colorless(self):
        # Positive: printed green card
        card = _card("c-1", name="Color Probe", zone="battlefield")
        base = _base(name="Color Probe", type_line="Creature — Bear", colors=["G"], mana_cost="{1}{G}", mana_value=2.0)
        self.assertEqual(["G"], evaluate_card_characteristics(card, base)["colors"])
        # Replace: Layer 5 set_colors overrides printed color
        set_r = _eff("c-r", Layer.COLOR, "5", 1, ContinuousOperation("set_colors", ("R",)))
        self.assertEqual(["R"], evaluate_card_characteristics(card, base, runtime_effects=(set_r,))["colors"])
        # Interaction: add_colors adds in WUBRG order; remove_colors strips one color; remove_all_colors -> colorless
        add_u = _eff("c-u", Layer.COLOR, "5", 2, ContinuousOperation("add_colors", ("U",)))
        self.assertEqual(["U", "R"], evaluate_card_characteristics(card, base, runtime_effects=(set_r, add_u))["colors"])
        rm_r = _eff("c-rm", Layer.COLOR, "5", 3, ContinuousOperation("remove_colors", ("R",)))
        self.assertEqual(["U"], evaluate_card_characteristics(card, base, runtime_effects=(set_r, add_u, rm_r))["colors"])
        rm_all = _eff("c-none", Layer.COLOR, "5", 4, ContinuousOperation("remove_all_colors"))
        self.assertEqual([], evaluate_card_characteristics(card, base, runtime_effects=(set_r, add_u, rm_all))["colors"])
        # Positive: giving a color to a colorless object
        colorless = _base(name="Artifact Probe", type_line="Artifact", colors=[], mana_cost="{2}", mana_value=2.0, power=None, toughness=None)
        self.assertEqual(["W"], evaluate_card_characteristics(card, colorless, runtime_effects=(_eff("c-w", Layer.COLOR, "5", 1, ContinuousOperation("add_colors", ("W",))),))["colors"])
        # Negative: later set_colors timestamp wins over earlier add_colors
        set_g = _eff("c-g", Layer.COLOR, "5", 5, ContinuousOperation("set_colors", ("G",)))
        self.assertEqual(["G"], evaluate_card_characteristics(card, base, runtime_effects=(add_u, set_g))["colors"])

    def test_cr202_3b_transform_back_face_original_vs_copy_mana_value(self):
        record = SimpleNamespace(
            oracle_id="transform-oracle-1",
            layout="transform",
            name="Front // Back",
            faces=(
                {"name": "Front Face", "mana_cost": "{2}{G}"},
                {"name": "Back Face", "mana_cost": ""},
            ),
        )
        # Positive: original transforming back face uses front face's mana cost (MV 3)
        self.assertEqual(3.0, current_face_mana_value(record, record.faces[1]))
        self.assertEqual(3.0, current_face_mana_value(record, record.faces[0]))
        # Negative/Interaction: copied back face keeps empty mana cost and MV 0 (CR 202.3b / 707.2)
        original_back = CardInstance(
            object_id="tx-back",
            ref="tx-back",
            oracle_id="transform-oracle-1",
            printed_name="Back Face",
            owner="A",
            controller="A",
            zone="battlefield",
            active_face="Back Face",
        )
        base_back = _base(name="Back Face", mana_cost="", mana_value=3.0)
        copied = copiable_card_characteristics(original_back, record, base_back)
        self.assertEqual("", copied["mana_cost"])
        self.assertEqual(0.0, copied["mana_value"])
        # Copy of the back face via copy_overrides also evaluates to MV 0
        clone = _card(
            "tx-clone",
            name="Back Face",
            annotations={"copy_overrides": copied},
        )
        clone_eff = evaluate_card_characteristics(clone, _base(name="Clone", mana_cost="{1}{U}", mana_value=2.0))
        self.assertEqual(0.0, clone_eff["mana_value"])

    def test_cr205_1a_type_replacement_instant_sorcery_and_subtype_correlation(self):
        # Positive: set_types replaces card types and drops uncorrelated subtypes
        card = _card("t-1", name="Land Probe")
        base = _base(type_line="Artifact Creature — Construct Equipment", power="2", toughness="2")
        set_land = _eff("e1", Layer.TYPE, "4", 1, ContinuousOperation("set_types", ("Land",), field="card_types"))
        res = evaluate_card_characteristics(card, base, runtime_effects=(set_land,))
        ct, sub, _ = type_parts(res["type_line"])
        self.assertEqual({"land"}, ct)
        self.assertEqual(set(), sub)

        # Interaction: instant/sorcery type is retained across set_types
        spell = _card("t-2", name="Spell Probe", zone="stack")
        spell_base = _base(type_line="Instant — Arcane", power=None, toughness=None)
        set_enchant = _eff("e2", Layer.TYPE, "4", 1, ContinuousOperation("set_types", ("Enchantment",), field="card_types"))
        spell_res = evaluate_card_characteristics(spell, spell_base, runtime_effects=(set_enchant,))
        sct, ssub, _ = type_parts(spell_res["type_line"])
        self.assertEqual({"instant", "enchantment"}, sct)
        self.assertEqual({"arcane"}, ssub)

        # Interaction: set_types on subtypes replaces only the named subtype family
        set_wizard = _eff("e3", Layer.TYPE, "4", 2, ContinuousOperation("set_types", ("Wizard",), field="subtypes"))
        res_sub = evaluate_card_characteristics(card, base, runtime_effects=(set_wizard,))
        ct3, sub3, _ = type_parts(res_sub["type_line"])
        self.assertEqual({"artifact", "creature"}, ct3)
        self.assertEqual({"equipment", "wizard"}, sub3)

        # Interaction: remove_types drops subtypes correlated only with the lost card type
        rm_creature = _eff("e4", Layer.TYPE, "4", 3, ContinuousOperation("remove_types", ("Creature",), field="card_types"))
        res_rm = evaluate_card_characteristics(card, base, runtime_effects=(rm_creature,))
        ct4, sub4, _ = type_parts(res_rm["type_line"])
        self.assertEqual({"artifact"}, ct4)
        self.assertEqual({"equipment"}, sub4)

        # Negative: removing a subtype leaves card types untouched
        rm_eq = _eff("e5", Layer.TYPE, "4", 4, ContinuousOperation("remove_types", ("Equipment",), field="subtypes"))
        res_rm_sub = evaluate_card_characteristics(card, base, runtime_effects=(rm_eq,))
        ct5, sub5, _ = type_parts(res_rm_sub["type_line"])
        self.assertEqual({"artifact", "creature"}, ct5)
        self.assertEqual({"construct"}, sub5)

    def test_cr205_1b_in_addition_and_artifact_creature_retain_prior_types(self):
        card = _card("t-1b", name="Retain Probe")
        base = _base(type_line="Legendary Land — Forest", power=None, toughness=None)
        # Positive: add_types retains prior card types, supertypes, and subtypes
        add_cre = _eff("e1", Layer.TYPE, "4", 1, ContinuousOperation("add_types", ("Creature",), field="card_types"))
        r1 = evaluate_card_characteristics(card, base, runtime_effects=(add_cre,))
        ct1, sub1, sup1 = type_parts(r1["type_line"])
        self.assertEqual({"land", "creature"}, ct1)
        self.assertEqual({"forest"}, sub1)
        self.assertEqual({"legendary"}, sup1)
        # Interaction: set_types(["Artifact", "Creature"]) retains prior card types and subtypes per CR 205.1b
        set_ac = _eff("e2", Layer.TYPE, "4", 2, ContinuousOperation("set_types", ("Artifact", "Creature"), field="card_types"))
        r2 = evaluate_card_characteristics(card, base, runtime_effects=(set_ac,))
        ct2, sub2, sup2 = type_parts(r2["type_line"])
        self.assertEqual({"artifact", "creature", "land"}, ct2)
        self.assertEqual({"forest"}, sub2)
        self.assertEqual({"legendary"}, sup2)
        # Negative: plain set_types(["Creature"]) without Artifact Creature does NOT retain Land
        set_c = _eff("e3", Layer.TYPE, "4", 3, ContinuousOperation("set_types", ("Creature",), field="card_types"))
        r3 = evaluate_card_characteristics(card, base, runtime_effects=(set_c,))
        ct3, sub3, sup3 = type_parts(r3["type_line"])
        self.assertEqual({"creature"}, ct3)
        self.assertEqual(set(), sub3)
        self.assertEqual({"legendary"}, sup3)

    def test_cr205_3c_3d_subtype_correlation_and_disallowed_gain(self):
        # 205.3c: multi-type correlation separates each subtype to its matching card type
        subtypes = ("Equipment", "Forest", "Goblin", "Aura", "Jace", "Arcane")
        self.assertEqual({"Equipment", "Goblin"}, correlated_subtypes(subtypes, ("Artifact", "Creature")))
        self.assertEqual({"Forest", "Aura"}, correlated_subtypes(subtypes, ("Land", "Enchantment")))
        self.assertEqual({"Jace", "Arcane"}, correlated_subtypes(subtypes, ("Planeswalker", "Instant")))
        # 205.3d: noncreature artifact cannot gain creature or land subtype
        art = _card("t-3d", name="Gear Probe")
        base = _base(type_line="Artifact — Equipment", power=None, toughness=None)
        add_bad = _eff("e1", Layer.TYPE, "4", 1, ContinuousOperation("add_types", ("Goblin", "Forest"), field="subtypes"))
        r1 = evaluate_card_characteristics(art, base, runtime_effects=(add_bad,))
        self.assertEqual({"equipment"}, type_parts(r1["type_line"])[1])
        # Interaction: once animated into a Creature, it can gain Goblin (still not Forest)
        add_cre = _eff("e0", Layer.TYPE, "4", 0, ContinuousOperation("add_types", ("Creature",), field="card_types"))
        r2 = evaluate_card_characteristics(art, base, runtime_effects=(add_cre, add_bad))
        self.assertEqual({"equipment", "goblin"}, type_parts(r2["type_line"])[1])

    def test_cr205_4a_all_five_supertypes_parsed_and_preserved(self):
        expected = {"basic", "legendary", "ongoing", "snow", "world"}
        self.assertEqual(expected, set(CARD_SUPERTYPES))
        for sup in sorted(expected):
            with self.subTest(supertype=sup):
                ct, sub, parsed = type_parts(f"{sup.title()} Artifact — Clue")
                self.assertEqual({"artifact"}, ct)
                self.assertEqual({"clue"}, sub)
                self.assertEqual({sup}, parsed)
        # Interaction: multiple supertypes preserved through Layer 4 type change
        card = _card("t-4a", name="Super Probe")
        base = _base(type_line="Legendary Snow Artifact", power=None, toughness=None)
        set_land = _eff("e1", Layer.TYPE, "4", 1, ContinuousOperation("set_types", ("Land",), field="card_types"))
        res = evaluate_card_characteristics(card, base, runtime_effects=(set_land,))
        self.assertEqual({"legendary", "snow"}, type_parts(res["type_line"])[2])
        self.assertEqual({"land"}, type_parts(res["type_line"])[0])


class RulesCr208And209Tests(unittest.TestCase):
    def test_cr208_3_noncreature_permanent_suppresses_pt_while_off_board_keeps_printed(self):
        veh_base = _base(type_line="Artifact — Vehicle", power="3", toughness="4")
        # Positive: Vehicle on battlefield has no power/toughness
        bf_veh = _card("v-bf", name="Vehicle Probe", zone="battlefield")
        bf_res = evaluate_card_characteristics(bf_veh, veh_base, include_base_power=True)
        self.assertIsNone(bf_res["power"])
        self.assertIsNone(bf_res["toughness"])
        self.assertIsNone(bf_res["base_power"])
        self.assertIsNone(bf_res["base_toughness"])
        # Interaction: Vehicle off the battlefield retains its printed power/toughness
        gy_veh = _card("v-gy", name="Vehicle Probe", zone="graveyard")
        gy_res = evaluate_card_characteristics(gy_veh, veh_base, include_base_power=True)
        self.assertEqual("3", gy_res["power"])
        self.assertEqual("4", gy_res["toughness"])
        # Negative: noncreature without printed P/T has None in both zones
        rock_base = _base(type_line="Artifact", power=None, toughness=None)
        for zone in ("battlefield", "graveyard"):
            rock = _card(f"rock-{zone}", name="Rock", zone=zone)
            res = evaluate_card_characteristics(rock, rock_base)
            self.assertIsNone(res["power"])
            self.assertIsNone(res["toughness"])

    def test_cr208_3a_dormant_pt_effects_activate_when_noncreature_becomes_creature(self):
        art = _card("d-1", name="Dormant Artifact", zone="battlefield")
        base = _base(type_line="Artifact", power=None, toughness=None)
        set_44 = _eff("e-7b", Layer.POWER_TOUGHNESS, "7b", 1, ContinuousOperation("set_power_toughness", (4, 4)))
        mod_12 = _eff("e-7c", Layer.POWER_TOUGHNESS, "7c", 2, ContinuousOperation("modify_power_toughness", (1, 2)))
        # Negative: while noncreature, P/T effects are dormant (no P/T on permanent)
        dormant = evaluate_card_characteristics(art, base, runtime_effects=(set_44, mod_12))
        self.assertIsNone(dormant["power"])
        self.assertIsNone(dormant["toughness"])
        # Positive + Interaction: once animated by Layer 4, dormant 7b/7c effects apply immediately
        animate = _eff("e-4", Layer.TYPE, "4", 3, ContinuousOperation("add_types", ("Creature",), field="card_types"))
        awake = evaluate_card_characteristics(art, base, runtime_effects=(set_44, mod_12, animate))
        self.assertEqual("5", awake["power"])
        self.assertEqual("6", awake["toughness"])

    def test_cr208_4a_4b_base_pt_setting_vs_modifiers(self):
        card = _card("b-1", name="Base Probe", zone="battlefield")
        base = _base(type_line="Creature — Bear", power="2", toughness="2")
        set_11 = _eff("e-7b-1", Layer.POWER_TOUGHNESS, "7b", 1, ContinuousOperation("set_power_toughness", (1, 1)))
        mod_23 = _eff("e-7c-1", Layer.POWER_TOUGHNESS, "7c", 2, ContinuousOperation("modify_power_toughness", (2, 3)))
        # Positive (208.4a): 7b sets base 1/1, 7c modifies to 3/4
        r1 = evaluate_card_characteristics(card, base, runtime_effects=(set_11, mod_23), include_base_power=True)
        self.assertEqual("3", r1["power"])
        self.assertEqual("4", r1["toughness"])
        # Positive (208.4b): base_power/base_toughness ignore 7c modifier
        self.assertEqual(1, r1["base_power"])
        self.assertEqual(1, r1["base_toughness"])
        # Interaction: later 7b overwrites earlier 7b base to 5/5 while earlier 7c +2/+3 still applies on top -> 7/8
        set_55 = _eff("e-7b-2", Layer.POWER_TOUGHNESS, "7b", 3, ContinuousOperation("set_power_toughness", (5, 5)))
        r2 = evaluate_card_characteristics(card, base, runtime_effects=(set_11, mod_23, set_55), include_base_power=True)
        self.assertEqual("7", r2["power"])
        self.assertEqual("8", r2["toughness"])
        self.assertEqual(5, r2["base_power"])
        self.assertEqual(5, r2["base_toughness"])

    def test_cr208_5_creature_with_missing_pt_evaluates_to_zero(self):
        base = _base(type_line="Creature — Shapeshifter", power=None, toughness=None)
        for zone in ("battlefield", "graveyard"):
            card = _card(f"m-{zone}", name="Missing PT", zone=zone)
            res = evaluate_card_characteristics(card, base, include_base_power=True)
            self.assertEqual("0", res["power"])
            self.assertEqual("0", res["toughness"])
            self.assertEqual(0, res["base_power"])
            self.assertEqual(0, res["base_toughness"])
        # Partial missing: only power missing -> power 0, toughness preserved
        half = _base(type_line="Creature — Wall", power=None, toughness="5")
        card = _card("m-half", name="Half PT", zone="battlefield")
        res_half = evaluate_card_characteristics(card, half, include_base_power=True)
        self.assertEqual("0", res_half["power"])
        self.assertEqual("5", res_half["toughness"])

    def test_cr209_1_planeswalker_printed_loyalty_off_board_and_live_counters_on_board(self):
        # Off-battlefield: printed loyalty retained for planeswalker, cleared if non-planeswalker
        pw_gy = _card("pw-gy", name="Jace Probe", zone="graveyard")
        gy_res = {"type_line": "Legendary Planeswalker — Jace", "loyalty": "4"}
        LiveCharacteristics.project(pw_gy, gy_res)
        self.assertEqual("4", gy_res["loyalty"])
        non_pw_gy = {"type_line": "Artifact", "loyalty": "4"}
        LiveCharacteristics.project(pw_gy, non_pw_gy)
        self.assertIsNone(non_pw_gy["loyalty"])
        # On-battlefield: loyalty equals live loyalty counters when planeswalker, None otherwise
        pw_bf = _card("pw-bf", name="Jace Probe", zone="battlefield", counters={"loyalty": 3})
        bf_res = {"type_line": "Legendary Planeswalker — Jace", "loyalty": "4"}
        LiveCharacteristics.project(pw_bf, bf_res)
        self.assertEqual("3", bf_res["loyalty"])
        non_pw_bf = {"type_line": "Artifact", "loyalty": "4"}
        LiveCharacteristics.project(pw_bf, non_pw_bf)
        self.assertIsNone(non_pw_bf["loyalty"])


class RulesCr802MultiplayerCombatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = TemporaryDirectory()
        db_path = Path(cls._tmp.name) / "cr802.sqlite3"
        build_fixture_database(
            [ROOT / "tests/fixtures/bound-effect-program-cards.json"],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.deck = DeckDefinition(
            "CR 802 Fixture",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls._tmp.cleanup()

    def _session(self, seed: int):
        return make_rules_fixture_session(self.db, self.deck, self.deck, players=4, seed=seed)

    def _creature(self, host, seat: str, ref: str, *, power: str = "2", toughness: str = "2", keywords: list[str] | None = None):
        base_oracle = self.db.lookup("Generic Bound Body").oracle_id
        card = CardInstance(
            object_id=f"c:{ref}",
            ref=ref,
            oracle_id=base_oracle,
            printed_name=ref,
            owner=seat,
            controller=seat,
            zone="battlefield",
            known_to=list(host.seats),
            revealed_to=list(host.seats),
            annotations={"copy_overrides": _base(name=ref, power=power, toughness=toughness, keywords=keywords or [])},
            temporary_keywords=list(keywords or []),
        )
        host.state.cards[card.object_id] = card
        host.state.players[seat].zones["battlefield"].append(card.object_id)
        return card

    def _enter_declare_blockers(self, host, attacker_targets: list[tuple[CardInstance, str]]):
        host.permissions.invalidate_current()
        host.state.pending_decision = None
        host.state.priority_player = None
        host.state.priority_passes = []
        host.state.started = True
        host.state.active_player = "A"
        host.state.phase = "combat"
        host.state.step = "declare_blockers"
        host.state.phase_index = TURN_STEPS.index(("combat", "declare_blockers"))
        for card, target in attacker_targets:
            card.attacking = target
        host.state.combat = CombatState(
            attackers_declared=True,
            attackers={card.object_id: target for card, target in attacker_targets},
            defending_players=sorted({target for _, target in attacker_targets}),
        )
        host._begin_blocker_decisions()

    def test_cr802_3b_band_members_must_attack_same_defender(self):
        session = self._session(80230)
        host = session.engine
        lead = self._creature(host, "A", "band-lead", keywords=["Banding"])
        ally = self._creature(host, "A", "band-ally")
        # Negative: band attacking two different defenders fails closed
        with self.assertRaisesRegex(GameRuleError, "same defender"):
            prepare_attack_bands(
                host,
                [(lead, {"target": "B"}), (ally, {"target": "C"})],
                [[lead.ref, ally.ref]],
            )
        # Positive: band attacking the same defender succeeds
        bands = prepare_attack_bands(
            host,
            [(lead, {"target": "B"}), (ally, {"target": "B"})],
            [[lead.ref, ally.ref]],
        )
        self.assertEqual(1, len(bands))
        self.assertEqual(2, len(bands[0].members))

    def test_cr802_4_4a_4b_apnap_isolated_multi_defender_blockers_and_replay(self):
        session = self._session(80240)
        host = session.engine
        atk_b = self._creature(host, "A", "atk-b")
        atk_c = self._creature(host, "A", "atk-c")
        blk_b = self._creature(host, "B", "blk-b")
        blk_c = self._creature(host, "C", "blk-c")
        self._creature(host, "D", "blk-d")
        self._enter_declare_blockers(host, [(atk_b, "B"), (atk_c, "C")])
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()

        # CR 802.4: only attacked defenders B and C declare blockers, in APNAP order
        self.assertEqual(["B", "C"], host._attacked_defending_players())
        self.assertEqual(["B"], host.state.pending_decision.actors)

        # CR 802.4b: B's offer isolates B's blockers and attackers attacking B
        b_ctx = session.packet("pilot:B", full=True)["decision"]["ctx"]
        self.assertEqual([atk_b.ref], b_ctx["attackers"])
        self.assertEqual([blk_b.ref], b_ctx["blockers"])
        self.assertNotIn(atk_c.ref, b_ctx["attackers"])
        self.assertNotIn(blk_c.ref, b_ctx["blockers"])

        # CR 802.4a: wrong-seat blocker, wrong-defender attacker, and wrong actor fail atomically
        before = authoritative_state_hash(host.state)
        for principal, blocks in (
            ("pilot:C", {blk_c.ref: atk_c.ref}),
            ("pilot:B", {blk_c.ref: atk_b.ref}),
            ("pilot:B", {blk_b.ref: atk_c.ref}),
        ):
            res = session.act(principal, {"action_id": "block", "blocks": blocks})
            self.assertFalse(res.ok, f"Expected failure for {principal} {blocks}")
            self.assertEqual(before, authoritative_state_hash(host.state))

        # Positive: B declares legal block -> C is prompted next (skipping D)
        b_ok = session.act("pilot:B", {"action_id": "block", "blocks": {blk_b.ref: atk_b.ref}})
        self.assertTrue(b_ok.ok, b_ok.summary)
        self.assertEqual(["C"], host.state.pending_decision.actors)
        c_ctx = session.packet("pilot:C", full=True)["decision"]["ctx"]
        self.assertEqual([atk_c.ref], c_ctx["attackers"])
        self.assertEqual([blk_c.ref], c_ctx["blockers"])
        c_ok = session.act("pilot:C", {"action_id": "block", "blocks": {blk_c.ref: atk_c.ref}})
        self.assertTrue(c_ok.ok, c_ok.summary)
        self.assertTrue(host.state.combat.blockers_declared)
        self.assertEqual([blk_b.object_id], host.state.combat.blockers[atk_b.object_id])
        self.assertEqual([blk_c.object_id], host.state.combat.blockers[atk_c.object_id])

        # Replay: full saved record verifies cleanly
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "cr802_blocks"
            session.save(target)
            self.assertTrue(replay_record(target, self.db, verify=True)["ok"])


class RulesCr800PlayerExitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = TemporaryDirectory()
        db_path = Path(cls._tmp.name) / "cr800.sqlite3"
        build_fixture_database(
            [ROOT / "tests/fixtures/bound-effect-program-cards.json"],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.deck = DeckDefinition(
            "CR 800 Fixture",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls._tmp.cleanup()

    def _session(self, seed: int):
        return make_rules_fixture_session(self.db, self.deck, self.deck, players=4, seed=seed)

    def test_cr800_4a_owned_objects_leave_stack_noncards_cease_and_priority_passes(self):
        session = self._session(80040)
        host = session.engine
        # Put a permanent owned by B on B's battlefield and a noncard ability owned/controlled by B on stack
        b_perm_id = host.state.players["B"].zones["hand"][0]
        host.move_card(b_perm_id, "battlefield", reason="fixture", log=False)
        b_ability = StackItem("b-src", "S-B1", "triggered_ability", "B", "B trigger")
        host.state.stack.append(b_ability)
        # B holds turn control over A (should end when B leaves)
        host.state.players["A"].stats["turn_controlled_by"] = "B"
        # B currently has priority
        host.state.priority_player = "B"
        host._eliminate_players(["B"], reason="conceded")
        # Positive: B is eliminated, owned permanent left the game, noncard stack item ceased to exist
        self.assertIn("B", host.state.eliminated_players)
        self.assertEqual("outside", host.state.cards[b_perm_id].zone)
        self.assertFalse(any(item.ref == "S-B1" for item in host.state.stack))
        # Interaction: turn-control grant held by B ends; priority passes to next live seat C
        self.assertNotIn("turn_controlled_by", host.state.players["A"].stats)
        self.assertEqual("C", host.state.priority_player)
        # Negative: seat A remains in the game and unaffected
        self.assertNotIn("A", host.state.eliminated_players)
        self.assertTrue(host.state.players["A"].in_game)

    def test_cr800_4b_control_transfer_to_departed_player_is_suppressed(self):
        session = self._session(80041)
        host = session.engine
        a_perm_id = host.state.players["A"].zones["hand"][0]
        host.move_card(a_perm_id, "battlefield", reason="fixture", log=False)
        host._eliminate_players(["D"], reason="conceded")
        before = authoritative_state_hash(host.state)
        # Negative: object cannot change to control of departed player D
        host.change_control(a_perm_id, "D")
        self.assertEqual("A", host.state.cards[a_perm_id].controller)
        self.assertEqual(before, authoritative_state_hash(host.state))
        # Positive: control transfer to live player B still succeeds
        host.change_control(a_perm_id, "B")
        self.assertEqual("B", host.state.cards[a_perm_id].controller)

    def test_cr800_4k_departed_player_extra_and_normal_turns_are_skipped(self):
        session = self._session(80042)
        host = session.engine
        host.state.turn_order = list("ABCD")
        host.state.extra_turns = [TurnEntry("t-b", "B", extra=True), TurnEntry("t-c", "C", extra=True)]
        host._eliminate_players(["B"], reason="conceded")
        # Positive: extra turn for departed B is retired while live C keeps theirs
        self.assertEqual(["C"], [entry.player for entry in host.state.extra_turns])
        # Interaction: normal turn order after A skips departed B and lands on C
        self.assertEqual("C", host._next_active_after("A"))
        # Negative: departed seat D also skipped when both B and D are out
        host._eliminate_players(["D"], reason="conceded")
        self.assertEqual("A", host._next_active_after("C"))


if __name__ == "__main__":
    unittest.main()
