"""Wave 2 hermetic promotion tests for CR 202.3a/d, 205.3e, 208.2a, 508.4e, 800.4c–m, and 802.2a."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT, make_rules_fixture_session
from quorune.carddb import CardDatabase, _catalog_mana_value
from quorune.characteristic_evaluation import evaluate_card_characteristics, type_parts
from quorune.characteristic_fragments import (
    CharacteristicQuantityScope,
    CharacteristicQuantitySpec,
    QueryPowerToughnessDefinitionSpec,
)
from quorune.combat_damage_engine_adapter import current_combat_damage_snapshot
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectError,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.object_predicate import ObjectQuerySpec
from quorune.continuous_effect_state import expire_next_turn_continuous_effects
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance, CombatState, StackItem
from quorune.player_result_events import settle_still_controlled_permanents
from quorune.rules.attacking_card_entry import AttackingEntryRecipient, merge_attacking_recipients
from quorune.rules.face_characteristic_values import current_face_mana_value, printed_face_mana_value
from quorune.rules.fuse_model import FuseHalf, FuseSpec
from quorune.rules.symbol_mana_value import mana_value_of_cost
from quorune.trigger_batches import begin_pending_trigger_placement
from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch
from quorune.turn_history import last_turn_action_count, record_committed_land_play
from scripts.build_test_database import build_fixture_database


def _fixture_db(tmp: TemporaryDirectory) -> tuple[CardDatabase, DeckDefinition]:
    db_path = Path(tmp.name) / "w46-w2.sqlite3"
    build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json"], db_path)
    db = CardDatabase(db_path)
    deck = DeckDefinition(
        "W46 W2 Fixture",
        [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
        ["Generic Bound Commander"],
    )
    return db, deck


def _base_card_data(
    name: str = "Probe",
    type_line: str = "Creature — Human",
    *,
    power: str | None = "2",
    toughness: str | None = "2",
    mana_cost: str = "{1}{W}",
    mana_value: float = 2.0,
    ability_fragments: list | None = None,
) -> dict:
    return {
        "name": name,
        "type_line": type_line,
        "mana_cost": mana_cost,
        "mana_value": mana_value,
        "oracle_text": "",
        "colors": [],
        "keywords": [],
        "power": power,
        "toughness": toughness,
        "ability_fragments": list(ability_fragments or []),
        "activated_abilities": [],
    }


def _card(
    object_id: str,
    *,
    zone: str = "battlefield",
    owner: str = "A",
    annotations: dict | None = None,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=object_id,
        oracle_id=object_id,
        printed_name="Probe",
        owner=owner,
        controller=owner,
        zone=zone,
        annotations=dict(annotations or {}),
    )


class RulesCr202And205And208And508Wave2Tests(unittest.TestCase):
    def test_cr202_3a_missing_mana_cost_is_zero_with_transform_exception(self):
        # Positive: land / token / no-cost faces have mana value 0
        self.assertEqual(0.0, printed_face_mana_value({"mana_cost": ""}))
        self.assertEqual(0.0, printed_face_mana_value({"mana_cost": None}))
        self.assertEqual(0.0, _catalog_mana_value({"layout": "normal", "mana_cost": ""}, has_faces=False))
        self.assertEqual(0.0, _catalog_mana_value({"layout": "token", "mana_cost": ""}, has_faces=False))
        # Interaction: transforming back face with no mana cost uses front face cost per CR 202.3b
        tx = SimpleNamespace(
            layout="transform",
            faces=({"name": "Front", "mana_cost": "{1}{R}"}, {"name": "Back", "mana_cost": ""}),
        )
        self.assertEqual(2.0, current_face_mana_value(tx, tx.faces[1]))
        # Negative: boolean and negative printed mana values fail closed
        with self.assertRaises(ValueError):
            printed_face_mana_value({"cmc": True})
        with self.assertRaises(ValueError):
            printed_face_mana_value({"mana_value": -2})

    def test_cr202_3d_split_off_stack_fused_and_single_half_mana_value(self):
        # Positive: off-stack split card sums both halves
        split_card = {
            "layout": "split",
            "card_faces": ({"mana_cost": "{1}{W}"}, {"mana_cost": "{2}{R}"}),
        }
        self.assertEqual(5.0, _catalog_mana_value(split_card, has_faces=True))
        # Interaction: fused spell on stack combines both halves; unfused uses only chosen half
        spec = FuseSpec(
            FuseHalf("left", "Beck", "{G}{U}", "Sorcery", ("G", "U")),
            FuseHalf("right", "Call", "{4}{W}{U}", "Sorcery", ("W", "U")),
        )
        self.assertEqual(8, spec.characteristic_values()["mana_value"])
        self.assertEqual(2.0, mana_value_of_cost("{G}{U}"))
        self.assertEqual(6.0, mana_value_of_cost("{4}{W}{U}"))
        # Negative: explicit malformed cost fails closed
        with self.assertRaises(Exception):
            mana_value_of_cost("not-a-cost")

    def test_cr205_3e_chosen_creature_subtype_validation(self):
        base = _base_card_data(type_line="Creature — Shapeshifter")
        # Positive: single valid creature subtype is canonicalized and added
        ok_card = _card("s-ok", annotations={"chosen_creature_type_adds_subtype": True, "chosen_creature_type": "elf"})
        res = evaluate_card_characteristics(ok_card, base)
        self.assertEqual({"shapeshifter", "elf"}, type_parts(res["type_line"])[1])
        # Negative: non-creature subtype, multi-subtype string, and unknown subtype fail closed
        for bad in ("Forest", "Elf Warrior", "NotARealType", ""):
            with self.subTest(bad=bad):
                bad_card = _card("s-bad", annotations={"chosen_creature_type_adds_subtype": True, "chosen_creature_type": bad})
                with self.assertRaises(ContinuousEffectError):
                    evaluate_card_characteristics(bad_card, base)

    def test_cr208_2a_star_cda_evaluates_everywhere_and_undetermined_defaults_zero(self):
        cda = QueryPowerToughnessDefinitionSpec(
            quantity=CharacteristicQuantitySpec(
                scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
                query=ObjectQuerySpec(zones=("battlefield",), types_any=("creature",)),
            ),
            define_power=True,
            define_toughness=True,
            schema_version=2,
            toughness_adjustment=1,
        )
        base = _base_card_data(type_line="Creature — Lhurgoyf", power="*", toughness="*+1", ability_fragments=[cda])
        # Positive: functions across battlefield, graveyard, and outside zones with live resolver
        for zone in ("battlefield", "graveyard", "outside"):
            with self.subTest(zone=zone):
                card = _card(f"cda-{zone}", zone=zone)
                res = evaluate_card_characteristics(card, base, query_count_resolver=lambda _spec: 4)
                self.assertEqual("4", res["power"])
                self.assertEqual("5", res["toughness"])
        # Interaction: without a resolver, undetermined * falls back to 0 preserving offset
        unres = evaluate_card_characteristics(_card("cda-gy-0", zone="graveyard"), base)
        self.assertEqual("0", unres["power"])
        self.assertEqual("1", unres["toughness"])
        # Negative: invalid resolver output fails closed
        with self.assertRaises(ContinuousEffectError):
            evaluate_card_characteristics(_card("cda-bad"), base, query_count_resolver=lambda _spec: "bad")

    def test_cr508_4e_multiple_attacking_entry_recipient_specifications_merge(self):
        target_b = AttackingEntryRecipient("B", None)
        target_c = AttackingEntryRecipient("C", None)
        # Positive: unrestricted None instructions preserve fixed recipient regardless of order
        self.assertEqual(target_b, merge_attacking_recipients(None, target_b))
        self.assertEqual(target_b, merge_attacking_recipients(target_b, None))
        self.assertEqual(target_b, merge_attacking_recipients(target_b, target_b))
        self.assertIsNone(merge_attacking_recipients(None, None))
        # Interaction: incompatible fixed recipients fail closed
        with self.assertRaises(ValueError):
            merge_attacking_recipients(target_b, target_c)
        # Negative: malformed type fails closed
        with self.assertRaises(ValueError):
            merge_attacking_recipients("B")


class RulesCr800And802Wave2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = TemporaryDirectory()
        cls.db, cls.deck = _fixture_db(cls._tmp)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls._tmp.cleanup()

    def _session(self, seed: int):
        return make_rules_fixture_session(self.db, self.deck, self.deck, players=4, seed=seed)

    def _add_creature(self, host, seat: str, ref: str, *, type_line: str = "Creature — Human"):
        oracle_id = self.db.lookup("Generic Bound Body").oracle_id
        card = CardInstance(
            object_id=f"c:{ref}",
            ref=ref,
            oracle_id=oracle_id,
            printed_name=ref,
            owner=seat,
            controller=seat,
            zone="battlefield",
            known_to=list(host.seats),
            revealed_to=list(host.seats),
            annotations={"copy_overrides": _base_card_data(name=ref, type_line=type_line)},
        )
        host.state.cards[card.object_id] = card
        host.state.players[seat].zones["battlefield"].append(card.object_id)
        return card

    def test_cr800_4c_ended_control_with_departed_owner_exiles_permanent(self):
        session = self._session(80043)
        host = session.engine
        # Permanent owned by A, controlled by B (owner A departs first -> permanent leaves with owner,
        # so simulate permanent owned by departed A still controlled by B, then B departs).
        perm = self._add_creature(host, "A", "stolen-perm")
        perm.controller = "B"
        host.state.players["A"].in_game = False
        host.state.eliminated_players.append("A")
        settle_still_controlled_permanents(host, ["B"], publish_departures=False)
        # Positive: no live fallback controller -> exiled
        self.assertEqual("exile", perm.zone)
        # Negative/Interaction: in non-journaled mode, live owner C regains control instead of exiling
        perm2 = self._add_creature(host, "C", "returned-perm")
        host.change_control(perm2.object_id, "D")
        host.state.control_history_version = None
        settle_still_controlled_permanents(host, ["D"], publish_departures=False)
        self.assertEqual("battlefield", perm2.zone)
        self.assertEqual("C", perm2.controller)

    def test_cr800_4d_departed_player_triggers_are_dropped_before_and_after_start(self):
        session = self._session(80048)
        host = session.engine
        items = [
            StackItem("src-a1", "S1", "triggered_ability", "A", "A trigger 1"),
            StackItem("src-a2", "S2", "triggered_ability", "A", "A trigger 2"),
            StackItem("src-b1", "S3", "triggered_ability", "B", "B trigger"),
            StackItem("src-c1", "S4", "triggered_ability", "C", "C trigger 1"),
            StackItem("src-c2", "S5", "triggered_ability", "C", "C trigger 2"),
        ]
        # Positive: before placement starts, departed B's trigger is dropped while A/C remain
        host._eliminate_players(["B"], reason="conceded")
        enqueue_trigger_batch(host, items)
        self.assertTrue(begin_pending_trigger_batch(host))
        batch = host.state.pending_trigger_batches[0]
        self.assertEqual(("A", "C"), tuple(group.controller for group in batch.groups))
        # Interaction: after placement has already started, a newly departed seat C is also dropped
        resumed = begin_pending_trigger_placement(batch, apnap_order=("A",))
        self.assertIsNotNone(resumed)
        self.assertEqual(("A",), tuple(group.controller for group in resumed.groups))
        # Negative: when all remaining trigger controllers have departed, batch becomes None
        self.assertIsNone(begin_pending_trigger_placement(resumed, apnap_order=("D",)))

    def test_cr800_4e_4h_departed_defender_damage_illegal_and_choice_transfers(self):
        session = self._session(80045)
        host = session.engine
        atk_b = self._add_creature(host, "A", "atk-dep")
        atk_c = self._add_creature(host, "A", "atk-live")
        atk_b.attacking = "B"
        atk_c.attacking = "C"
        host.state.turn_order = list("ABCD")
        host.state.active_player = "A"
        host.state.combat = CombatState(
            attackers_declared=True,
            attackers={atk_b.object_id: "B", atk_c.object_id: "C"},
            attack_target_context={
                atk_b.object_id: {"kind": "player", "target": "B", "defending_player": "B", "logical_object_id": None},
                atk_c.object_id: {"kind": "player", "target": "C", "defending_player": "C", "logical_object_id": None},
            },
            defending_players=["B", "C"],
        )
        host._eliminate_players(["B"], reason="conceded")
        snap = current_combat_damage_snapshot(host)
        by_oid = {row.source_object_id: row for row in snap.attacks}
        dep_rec = by_oid[atk_b.object_id].recipient
        live_rec = by_oid[atk_c.object_id].recipient
        # CR 800.4e: departed player recipient is marked inactive & illegal for combat damage
        self.assertFalse(dep_rec.defender_active)
        self.assertFalse(dep_rec.legal)
        self.assertTrue(live_rec.defender_active)
        self.assertTrue(live_rec.legal)
        # CR 800.4h: choice transfers to next active player in turn order (C), destination stays B
        self.assertEqual("B", dep_rec.defending_player)
        self.assertEqual("C", dep_rec.defending_choice_player)

    def test_cr800_4i_departed_player_last_turn_actions_expire_at_next_turn_boundary(self):
        session = self._session(80049)
        host = session.engine
        seat = host.state.active_player
        record_committed_land_play(host, seat, "land-incarnation")
        host._eliminate_players([seat], reason="conceded")
        # Positive: recorded action remains readable after departure
        self.assertEqual(1, last_turn_action_count(host.state, seat, "land_played"))
        # Interaction: visiting the departed seat's next turn boundary expires it
        host.turn_steps._visit_departed_turn_boundary(seat)
        self.assertEqual(0, last_turn_action_count(host.state, seat, "land_played"))
        # Negative: unknown action kind fails closed
        with self.assertRaises(ValueError):
            last_turn_action_count(host.state, seat, "private_hand")

    def test_cr800_4j_active_player_exit_keeps_turn_and_advances_priority(self):
        session = self._session(80044)
        host = session.engine
        host.state.turn_order = list("ABCD")
        host.state.active_player = "A"
        host.state.priority_player = "A"
        host._eliminate_players(["A"], reason="conceded")
        # Positive: active_player identity is retained for the remainder of the turn
        self.assertEqual("A", host.state.active_player)
        # Interaction: priority passes immediately to the next live seat B
        self.assertEqual("B", host.state.priority_player)
        # Negative: departed A is excluded from active seats
        self.assertNotIn("A", host.active_seats)

    def test_cr800_4m_departed_next_turn_continuous_effects_expire_only_at_boundary(self):
        session = self._session(80047)
        host = session.engine
        perm = self._add_creature(host, "A", "exp-perm")
        eff = ContinuousEffect(
            effect_id="w2-exp-1",
            source_id="src-1",
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            timestamp=1,
            operations=(ContinuousOperation("modify_power_toughness", (1, 1)),),
            duration=ContinuousEffectDuration.UNTIL_NEXT_TURN,
            origin=ContinuousEffectOrigin.RESOLUTION,
            expires_on_next_turn_of="B",
            locked_objects=(ContinuousObjectIdentity(perm.object_id, perm.logical_object_id),),
        )
        host.state.continuous_effects.append(eff)
        host._eliminate_players(["B"], reason="conceded")
        # Negative: does NOT expire immediately upon departure
        self.assertIn(eff, host.state.continuous_effects)
        # Positive: calling expiry for another player leaves it intact
        expire_next_turn_continuous_effects(host.state, "C", departed_turn=True)
        self.assertIn(eff, host.state.continuous_effects)
        # Interaction: expires when departed B's next turn boundary is visited
        host.turn_steps._visit_departed_turn_boundary("B")
        self.assertNotIn(eff, host.state.continuous_effects)

    def test_cr802_2a_defending_player_resolved_per_attacker(self):
        session = self._session(80220)
        host = session.engine
        atk_b = self._add_creature(host, "A", "atk-p-b")
        atk_pw = self._add_creature(host, "A", "atk-pw-c")
        pw_c = self._add_creature(host, "C", "pw-c", type_line="Legendary Planeswalker — Jace")
        host.state.combat = CombatState(
            attackers_declared=True,
            attackers={atk_b.object_id: "B", atk_pw.object_id: pw_c.ref},
            attack_target_context={
                atk_b.object_id: {"kind": "player", "target": "B", "defending_player": "B", "logical_object_id": None},
                atk_pw.object_id: {"kind": "planeswalker", "target": pw_c.ref, "defending_player": "C", "logical_object_id": pw_c.logical_object_id},
            },
            defending_players=["B", "C"],
        )
        # Positive: each attacker resolves strictly its own defending player
        self.assertEqual("B", host._defending_player_for_attacker(atk_b.object_id, "B"))
        self.assertEqual("C", host._defending_player_for_attacker(atk_pw.object_id, pw_c.ref))
        # Negative: mismatched target returns None
        self.assertIsNone(host._defending_player_for_attacker(atk_b.object_id, "C"))
        self.assertIsNone(host._defending_player_for_attacker(atk_pw.object_id, "B"))


if __name__ == "__main__":
    unittest.main()
