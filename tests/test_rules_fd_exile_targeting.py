"""CR 406.3 / 406.3a: face-down exiled cards have no targeting characteristics."""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from quorune.characteristic_evaluation import type_parts
from quorune.entry_designations import (
    CHOSEN_COLOR_TARGET_PREDICATE,
    CHOSEN_CREATURE_TYPE_TARGET_PREDICATE,
)
from quorune.model import CardInstance
from quorune.selection.targeting import TargetSelectionOwnerMixin
from quorune.target_forms import TargetCharacteristicForm
from quorune.target_numeric import (
    TargetNumericCharacteristic,
    TargetNumericCharacteristicSpec,
    TargetNumericComparison,
)
from quorune.target_predicates import _relative_power_matches
from quorune.targets import TargetGroup


class _MinimalTargetHost(TargetSelectionOwnerMixin):
    def __init__(self, players: dict[str, SimpleNamespace], cards: dict[str, CardInstance], data_map: dict[str, dict]):
        self.active_seats = tuple(players)
        self.state = SimpleNamespace(
            players=players,
            cards=cards,
            stack=[],
            active_player="A",
            phase="precombat_main",
            step="main",
            combat=SimpleNamespace(attackers={}, blockers={}, attack_target_context={}),
            turn_history=SimpleNamespace(),
            turn_sequence=1,
            revision=1,
            optimization_stats={seat: {"target_candidates_generated": 0} for seat in players},
            continuous_effects=[],
            resolution_effects=[],
        )
        self._data_map = data_map
        self.semantics = {}
        self.effective_reads: list[str] = []
        self.numeric_stat_reads: list[str] = []

    def _effective_ability_fragments(self, card):
        return ()

    def semantic_program_is_current_trusted(self, program):
        return False

    def _effective_card_data(self, card):
        self.effective_reads.append(card.ref)
        return dict(self._data_map.get(card.object_id, {}))

    def _type_parts(self, type_line: str):
        return type_parts(type_line)

    def _optimization_stats(self, seat: str):
        return self.state.optimization_stats.setdefault(seat, {"target_candidates_generated": 0})

    def _numeric_stat(self, object_id: str, stat: str) -> int:
        self.numeric_stat_reads.append(f"{object_id}:{stat}")
        raise AssertionError("Must not read numeric stats of a face-down exiled card")


def _make_card(
    object_id: str,
    *,
    owner: str = "B",
    controller: str | None = None,
    zone: str = "exile",
    face_down: bool = False,
    known_to: list[str] | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=object_id,
        oracle_id=f"oracle-{object_id}",
        printed_name=f"Card {object_id}",
        owner=owner,
        controller=owner if controller is None else controller,
        zone=zone,
        object_kind="card",
        face_down=face_down,
        known_to=list(known_to or []),
        revealed_to=[],
        annotations=dict(annotations or {}),
    )


class FaceDownExileTargetingTests(unittest.TestCase):
    def _fixture(self):
        fd_exile = _make_card(
            "fd-exile-card",
            owner="B",
            zone="exile",
            face_down=True,
            known_to=["A"],
            annotations={"continuous_power": 5, "continuous_toughness": 5},
        )
        public_exile = _make_card(
            "public-exile-creature",
            owner="B",
            zone="exile",
            face_down=False,
            known_to=["A", "B"],
        )
        fd_bf = _make_card(
            "fd-battlefield-perm",
            owner="B",
            zone="battlefield",
            face_down=True,
            known_to=["B"],
        )
        players = {
            "A": SimpleNamespace(zones={"exile": [], "battlefield": [], "graveyard": [], "command": []}, stats={}),
            "B": SimpleNamespace(zones={
                "exile": [fd_exile.object_id, public_exile.object_id],
                "battlefield": [fd_bf.object_id],
                "graveyard": [],
                "command": [],
            }, stats={}),
        }
        cards = {
            fd_exile.object_id: fd_exile,
            public_exile.object_id: public_exile,
            fd_bf.object_id: fd_bf,
        }
        data_map = {
            fd_exile.object_id: {
                "type_line": "Legendary Creature — Elf Shaman",
                "colors": ["G", "B"],
                "keywords": ["Flying"],
                "mana_value": 4,
                "power": "5",
                "toughness": "5",
            },
            public_exile.object_id: {
                "type_line": "Creature — Elf",
                "colors": ["G"],
                "keywords": [],
                "mana_value": 1,
                "power": "1",
                "toughness": "1",
            },
            fd_bf.object_id: {
                "type_line": "Creature",
                "colors": [],
                "keywords": [],
                "mana_value": 0,
                "power": "2",
                "toughness": "2",
            },
        }
        return _MinimalTargetHost(players, cards, data_map), fd_exile, public_exile, fd_bf

    def test_authorized_viewer_cannot_target_fd_exile_by_type_or_characteristics(self):
        host, fd_exile, public_exile, _ = self._fixture()
        groups = [
            TargetGroup(zones=("exile",), types_any=("creature",)),
            TargetGroup(zones=("exile",), types_all=("creature",)),
            TargetGroup(zones=("exile",), subtypes_any=("elf",)),
            TargetGroup(zones=("exile",), supertypes_any=("legendary",)),
            TargetGroup(zones=("exile",), keywords_all=("flying",)),
            TargetGroup(zones=("exile",), colors_any=("G",)),
            TargetGroup(zones=("exile",), colors_all=("G", "B")),
            TargetGroup(zones=("exile",), colorless=False),
            TargetGroup(zones=("exile",), color_count_min=1),
            TargetGroup(zones=("exile",), color_count_equal=2),
            TargetGroup(zones=("exile",), mana_value_min=1),
            TargetGroup(zones=("exile",), mana_value_equal=4),
            TargetGroup(zones=("exile",), creature=True),
            TargetGroup(zones=("exile",), land=True),
            TargetGroup(zones=("exile",), artifact=True),
            TargetGroup(zones=("exile",), enchantment=True),
            TargetGroup(
                zones=("exile",),
                characteristic_forms_any=(TargetCharacteristicForm(types_all=("creature",)),),
            ),
            TargetGroup(zones=("exile",), predicate="permanent_card"),
            TargetGroup(zones=("exile",), predicate="artifact_or_enchantment_or_nonbasic_land"),
            TargetGroup(zones=("exile",), predicate="damageable"),
            TargetGroup(zones=("exile",), predicate="player_or_planeswalker"),
            TargetGroup(zones=("exile",), predicate="player_or_creature_or_planeswalker"),
            TargetGroup(zones=("exile",), predicate=CHOSEN_COLOR_TARGET_PREDICATE),
            TargetGroup(zones=("exile",), predicate=CHOSEN_CREATURE_TYPE_TARGET_PREDICATE),
        ]
        for group in groups:
            for viewer in ("A", "B"):
                with self.subTest(group=group, viewer=viewer):
                    host.effective_reads.clear()
                    rows = host._target_candidate_rows(viewer, group)
                    refs = [row["ref"] for row in rows]
                    self.assertNotIn(fd_exile.ref, refs)
                    self.assertNotIn(fd_exile.ref, host.effective_reads)
                    candidates = host._target_candidates(viewer, group)
                    self.assertNotIn(fd_exile.ref, candidates)

        # Positive control: face-up exiled creature stays visible in both APIs.
        creature_group = TargetGroup(zones=("exile",), types_any=("creature",))
        self.assertEqual([public_exile.ref], [r["ref"] for r in host._target_candidate_rows("A", creature_group)])
        self.assertEqual([public_exile.ref], host._target_candidates("A", creature_group))

    def test_unrestricted_exile_keeps_fd_card_with_zeroed_characteristics_and_viewer_parity(self):
        host, fd_exile, public_exile, _ = self._fixture()
        for group in (
            TargetGroup(zones=("exile",), categories=("card",)),
            TargetGroup(zones=("exile",), categories=("card",), face_down=True),
        ):
            rows_a = {r["ref"]: r for r in host._target_candidate_rows("A", group)}
            rows_b = {r["ref"]: r for r in host._target_candidate_rows("B", group)}
            self.assertEqual(set(rows_a), set(rows_b))
            self.assertIn(fd_exile.ref, rows_a)
            for viewer_rows in (rows_a, rows_b):
                row = viewer_rows[fd_exile.ref]
                self.assertEqual(set(), row["types"])
                self.assertEqual(set(), row["subtypes"])
                self.assertEqual(set(), row["supertypes"])
                self.assertEqual(set(), row["keywords"])
                self.assertEqual(set(), row["colors"])
                self.assertEqual(0.0, row["mana_value"])
                self.assertIsNone(row["power"])
                self.assertIsNone(row["toughness"])
            self.assertNotIn(fd_exile.ref, host.effective_reads)
            self.assertEqual(
                host._target_candidates("A", group),
                host._target_candidates("B", group),
            )
            if group.face_down is True:
                self.assertEqual([fd_exile.ref], host._target_candidates("A", group))
            else:
                self.assertEqual([fd_exile.ref, public_exile.ref], host._target_candidates("A", group))

    def test_battlefield_face_down_permanent_remains_creature_target(self):
        host, fd_exile, public_exile, fd_bf = self._fixture()
        group = TargetGroup(zones=("battlefield", "exile"), types_any=("creature",))
        rows = host._target_candidate_rows("A", group)
        refs = [row["ref"] for row in rows]
        self.assertIn(fd_bf.ref, refs)
        self.assertIn(public_exile.ref, refs)
        self.assertNotIn(fd_exile.ref, refs)

    def test_concealed_graveyard_and_command_face_down_cards_do_not_leak(self):
        gy = _make_card(
            "fd-gy-card",
            owner="B",
            zone="graveyard",
            face_down=True,
            known_to=["B"],
            annotations={"continuous_power": 7, "continuous_toughness": 7},
        )
        cmd = _make_card(
            "fd-cmd-card",
            owner="B",
            zone="command",
            face_down=True,
            known_to=["B"],
            annotations={"continuous_power": 6, "continuous_toughness": 6},
        )
        players = {
            "A": SimpleNamespace(zones={"exile": [], "battlefield": [], "graveyard": [], "command": []}, stats={}),
            "B": SimpleNamespace(zones={
                "exile": [],
                "battlefield": [],
                "graveyard": [gy.object_id],
                "command": [cmd.object_id],
            }, stats={}),
        }
        cards = {gy.object_id: gy, cmd.object_id: cmd}
        data_map = {
            gy.object_id: {"type_line": "Creature — Zombie", "colors": ["B"], "mana_value": 3, "power": "7", "toughness": "7"},
            cmd.object_id: {"type_line": "Legendary Creature — Dragon", "colors": ["R"], "mana_value": 5, "power": "6", "toughness": "6"},
        }
        host = _MinimalTargetHost(players, cards, data_map)
        for zone, card in (("graveyard", gy), ("command", cmd)):
            char_group = TargetGroup(zones=(zone,), types_any=("creature",))
            self.assertEqual([], host._target_candidate_rows("A", char_group))
            self.assertEqual([], host._target_candidates("A", char_group))
            self.assertNotIn(card.ref, host.effective_reads)
            unrestricted = TargetGroup(zones=(zone,), categories=("card",))
            row = next(r for r in host._target_candidate_rows("A", unrestricted) if r["ref"] == card.ref)
            self.assertEqual(set(), row["types"])
            self.assertEqual(set(), row["colors"])
            self.assertEqual(0.0, row["mana_value"])
            self.assertIsNone(row["power"])
            self.assertIsNone(row["toughness"])

        gy_numeric = TargetGroup(
            zones=("graveyard",),
            categories=("card",),
            types_any=("creature",),
            numeric_characteristic=TargetNumericCharacteristicSpec(
                characteristic=TargetNumericCharacteristic.POWER,
                comparison=TargetNumericComparison.AT_MOST,
                value=7,
            ),
        )
        self.assertEqual([], host._target_candidate_rows("A", gy_numeric))
        self.assertEqual([], host._target_candidates("A", gy_numeric))
        self.assertNotIn(gy.ref, host.effective_reads)

    def test_relative_power_predicate_rejects_fd_exile_without_reading_stats(self):
        host, fd_exile, _, _ = self._fixture()
        group = TargetGroup(zones=("exile",), predicate="creature_power_less_than_source")
        self.assertFalse(_relative_power_matches(host, group, {"card": fd_exile, "zone": "exile"}))
        self.assertEqual([], host.numeric_stat_reads)


if __name__ == "__main__":
    unittest.main()
