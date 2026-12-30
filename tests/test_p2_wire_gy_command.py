from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import (
    discover_p2_face_handlers,
    reset_p2_face_registry_cache,
)
from capability_registry_support import registry_without_cap_transitive
# Constants migrated from retired quorune.compiler.p2_wire_gy_command to p2_wire_specs/sb_3.json.
CAP_ATTACHED_GY_REANIMATE = 'zone.reanimate.creature_with_attached_aura_equipment'
CAP_COUNTER_COST_THRESHOLD_EXILE = 'artifact.counter_cost.scry_draw_threshold_exile'
CAP_GY_EXILE_CONDITIONAL_FLIP = 'activation.graveyard.exile_opponent_conditional_flip'
CAP_PLAYER_COMMANDER_RETURN = 'zone.command.player_return_controlled_commanders'
CAP_SACRIFICE_X_AND_SELF_TOP = 'activation.graveyard.sacrifice_x_reanimate_and_self_top'
CAP_SHARED_X_MODAL = 'spell.modal.shared_x_multi_effect'
FACE_CHAMPION_OF_STRAY_SOULS = 'Champion of Stray Souls'
FACE_LEADERSHIP_VACUUM = 'Leadership Vacuum'
FACE_MAZEMIND_TOME = 'Mazemind Tome'
FACE_NEZUMI_GRAVEROBBER = 'Nezumi Graverobber'
FACE_PROFANE_COMMAND = 'Profane Command'
FACE_UNFINISHED_BUSINESS = 'Unfinished Business'
P2_FACE_HANDLERS = tuple(h for h in discover_p2_face_handlers(refresh=True) if h.source == "p2_wire_gy_command")
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY
from quorune.rules.p2_gy_command import (
    GraveyardSelfToLibraryTopRequest,
    PlayerCommanderReturnRequest,
    SacrificeXReanimateRequest,
    SharedXModalChoice,
    StateCounterThresholdExileTrigger,
    profane_style_shared_x_modal_spec,
    resolve_counter_threshold_exile_and_gain_life,
    resolve_player_commander_return,
    validate_graveyard_self_to_library_top,
    validate_sacrifice_x_reanimate,
)
from common import resolve_pinned_card_db

PINNED_DB = resolve_pinned_card_db()
PROFILE = "commander_review"
MODAL_CAPABILITY = "choice.modal.fixed_nonrepeating"

TARGET_SPECS: tuple[tuple[str, str, str, int], ...] = (
    # (lookup_name, wired_face_name, capability_id, expected_generated_program_count)
    ("Profane Command", FACE_PROFANE_COMMAND, MODAL_CAPABILITY, 1),
    ("Champion of Stray Souls", FACE_CHAMPION_OF_STRAY_SOULS, CAP_SACRIFICE_X_AND_SELF_TOP, 2),
    ("Nezumi Graverobber // Nighteyes the Desecrator", FACE_NEZUMI_GRAVEROBBER, CAP_GY_EXILE_CONDITIONAL_FLIP, 2),
    ("Leadership Vacuum", FACE_LEADERSHIP_VACUUM, CAP_PLAYER_COMMANDER_RETURN, 1),
    ("Mazemind Tome", FACE_MAZEMIND_TOME, CAP_COUNTER_COST_THRESHOLD_EXILE, 3),
    ("Unfinished Business", FACE_UNFINISHED_BUSINESS, CAP_ATTACHED_GY_REANIMATE, 0),
)

_CAP_DEPS: dict[str, tuple[str, ...]] = {
    CAP_SHARED_X_MODAL: ("life.gain.fixed_public_scope", "zone.reanimate.fixed_target"),
    CAP_SACRIFICE_X_AND_SELF_TOP: ("zone.reanimate.fixed_target", "zone.self_move.activated"),
    CAP_GY_EXILE_CONDITIONAL_FLIP: ("card.exile.public_graveyard", "permanent.flip.original_source"),
    CAP_PLAYER_COMMANDER_RETURN: ("zone.draw.library_to_hand",),
    CAP_COUNTER_COST_THRESHOLD_EXILE: (
        "counter.producer.fixed_effect",
        "library.scry.fixed_controller",
        "life.gain.fixed_public_scope",
        "trigger.placement.apnap",
        "zone.draw.library_to_hand",
    ),
    CAP_ATTACHED_GY_REANIMATE: (
        "attachment.aura.simple_object",
        "attachment.equip.fixed_mana",
        "zone.reanimate.fixed_target",
    ),
}

_FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_gy_command_capabilities.json")


def _registry_without(cap_id: str) -> CapabilityRegistry:
    return registry_without_cap_transitive(Path(DEFAULT_CAPABILITY_REGISTRY), cap_id)


class P2WireGyCommandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not Path(PINNED_DB).exists():
            raise unittest.SkipTest(f"Pinned DB not present: {PINNED_DB}")
        cls.pinned_db = CardDatabase(PINNED_DB)
        from quorune.rules.capabilities import load_default_capability_registry

        cls.reg_with_caps = load_default_capability_registry()
        cls.reg_without_cap = {cap_id: _registry_without(cap_id) for _, _, cap_id, _ in TARGET_SPECS}
        reset_p2_face_registry_cache()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.pinned_db.close()

    def test_p2_wire_gy_command_handlers_discovered_and_unique(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        discovered_faces = {name for h in handlers for name in h.face_names}
        expected_faces = {face_name for _, face_name, _, _ in TARGET_SPECS}
        generic = {FACE_MAZEMIND_TOME, FACE_LEADERSHIP_VACUUM}
        self.assertTrue(generic.isdisjoint(discovered_faces))
        self.assertTrue((expected_faces - generic).issubset(discovered_faces))
        self.assertEqual({face for h in P2_FACE_HANDLERS for face in h.face_names}, expected_faces - generic)
        for handler in P2_FACE_HANDLERS:
            self.assertEqual(1, len(handler.required_capabilities))

    def test_p2_wire_gy_command_all_six_cards_compile_exact_with_caps(self) -> None:
        for lookup_name, wired_face, cap_id, expected_programs in TARGET_SPECS:
            with self.subTest(card=lookup_name):
                rec = self.pinned_db.lookup(lookup_name)
                self.assertIsNotNone(rec)
                ir = compile_oracle_card(
                    rec,
                    capability_registry=self.reg_with_caps,
                    capability_profile=PROFILE,
                )
                self.assertEqual("exact", ir.status)
                self.assertEqual((), ir.material_residuals)
                programs = generated_programs(
                    self.pinned_db,
                    rec,
                    capability_registry=self.reg_with_caps,
                    capability_profile=PROFILE,
                )
                self.assertEqual(expected_programs, len(programs))

                wired = next(f for f in ir.faces if f.face_name == wired_face)
                self.assertTrue(wired.exact)
                self.assertEqual((), wired.residuals)
                if lookup_name == FACE_PROFANE_COMMAND:
                    node, = wired.nodes
                    program, = programs
                    self.assertIn(MODAL_CAPABILITY, node.capability_dependencies)
                    self.assertIn("target.cardinality.mana_announced_x", program.capability_dependencies)
                    self.assertEqual(2, program.target_schema["mode_count"])
                    self.assertEqual(4, len(program.target_schema["modes"]))
                for node in wired.nodes:
                    if cap_id in node.capability_dependencies:
                        self.assertEqual(lookup_name in {FACE_MAZEMIND_TOME, FACE_LEADERSHIP_VACUUM, FACE_PROFANE_COMMAND}, node.lowerable)
                        self.assertEqual(
                            tuple(sorted(node.capability_dependencies)),
                            node.capability_dependencies,
                        )
                        self.assertEqual(PROFILE, node.capability_profile)
                        self.assertIsNotNone(node.capability_fingerprint)

    def test_p2_wire_gy_command_already_exact_nodes_preserved_untouched(self) -> None:
        nezumi_rec = self.pinned_db.lookup("Nezumi Graverobber // Nighteyes the Desecrator")
        self.assertIsNotNone(nezumi_rec)
        nezumi_ir = compile_oracle_card(
            nezumi_rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        nighteyes = next(f for f in nezumi_ir.faces if f.face_name == "Nighteyes the Desecrator")
        self.assertEqual(1, len(nighteyes.nodes))
        self.assertTrue(nighteyes.nodes[0].exact)
        self.assertTrue(nighteyes.nodes[0].lowerable)
        self.assertEqual("reanimate-target-any-graveyard-permanent-v1", nighteyes.nodes[0].template_id)
        self.assertEqual(("zone.reanimate.fixed_target",), nighteyes.nodes[0].capability_dependencies)

        vacuum_rec = self.pinned_db.lookup("Leadership Vacuum")
        self.assertIsNotNone(vacuum_rec)
        vacuum_ir = compile_oracle_card(
            vacuum_rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        movement, draw_node = vacuum_ir.faces[0].nodes
        self.assertIn(CAP_PLAYER_COMMANDER_RETURN, movement.capability_dependencies)
        self.assertTrue(movement.lowerable)
        self.assertEqual("move_public_zone_set", movement.effects[0]["op"])
        self.assertEqual("command", movement.effects[0]["set"]["destination"])
        self.assertTrue(draw_node.exact)
        self.assertTrue(draw_node.lowerable)
        self.assertEqual("draw-controller-v1", draw_node.template_id)
        self.assertEqual(("zone.draw.library_to_hand",), draw_node.capability_dependencies)

    def test_p2_wire_gy_command_all_six_cards_fail_closed_without_cap(self) -> None:
        for lookup_name, wired_face, cap_id, _ in TARGET_SPECS:
            for label, reg in (
                ("missing_cap", self.reg_without_cap[cap_id]),
                ("no_registry", None),
            ):
                with self.subTest(card=lookup_name, mode=label):
                    rec = self.pinned_db.lookup(lookup_name)
                    self.assertIsNotNone(rec)
                    ir = compile_oracle_card(
                        rec,
                        capability_registry=reg,
                        capability_profile=PROFILE,
                    )
                    self.assertNotEqual("exact", ir.status)
                    self.assertTrue(ir.material_residuals)
                    wired = next(f for f in ir.faces if f.face_name == wired_face)
                    self.assertFalse(wired.exact)
                    blockers = {
                        b
                        for r in wired.residuals
                        for b in r.blockers
                    }
                    # Without a registry the legacy face still reports its own blocker.
                    face_cap = CAP_SHARED_X_MODAL if lookup_name == FACE_PROFANE_COMMAND else cap_id
                    expected = f"capability:missing:{cap_id}" if label == "missing_cap" else f"capability:{face_cap}"
                    self.assertIn(expected, blockers)

    def test_p2_wire_gy_command_profane_command_ruling_single_x(self) -> None:
        # Scryfall ruling (2007-10-01): X applies to each X in the spell's effect; paid once.
        spec = profane_style_shared_x_modal_spec()
        choice = SharedXModalChoice(
            actor="A",
            declared_x=3,
            chosen_modes=("lose_life", "reanimate_mv_le_x"),
            mode_targets=(("lose_life", ("B",)), ("reanimate_mv_le_x", ("gy_3",))),
        )
        self.assertEqual(3, choice.declared_x)
        self.assertEqual(2, spec.mode_count)
        with self.assertRaises(ValueError):
            SharedXModalChoice("A", -1, ("lose_life", "shrink_eot"), (("lose_life", ("B",)), ("shrink_eot", ("c",))))

    def test_p2_wire_gy_command_champion_rulings_targets_and_graveyard_only(self) -> None:
        # Scryfall rulings (2014-02-01):
        # 1. Last ability can be activated only if Champion is in your graveyard.
        # 2. Targets chosen before paying costs; cannot target a creature you sacrifice.
        class _FakeCard:
            def __init__(self, ref: str, zone: str, owner: str, oid: str, is_cre: bool = True) -> None:
                self.object_id = oid
                self.ref = ref
                self.zone = zone
                self.owner = owner
                self.controller = owner
                self.tapped = False
                self.phased_out = False
                self.logical_object_id = f"l:{oid}"
                self.entered_battlefield_turn_sequence = 0
                self.acquired_control_turn_count = 1
                self.temporary_keywords = ()
                self._is_cre = is_cre

        class _FakeState:
            def __init__(self, cards: dict[str, _FakeCard]) -> None:
                self.cards = cards
                self.players = {"A": object(), "B": object()}
                self.turn_sequence = 2

            def active_seats(self) -> tuple[str, ...]:
                return ("A", "B")

        class _FakeHost:
            def __init__(self, cards: dict[str, _FakeCard]) -> None:
                self.state = _FakeState(cards)

            def _effective_card_data(self, card: _FakeCard) -> dict:
                return {"type_line": "Creature — Skeleton" if card._is_cre else "Artifact", "keywords": ()}

            def _type_parts(self, type_line: str) -> tuple[set[str], set[str], set[str]]:
                left = type_line.split("—", 1)[0].casefold().split()
                return set(left), set(), set()

        champ = _FakeCard("champ", "battlefield", "A", "o1")
        sac = _FakeCard("sac", "battlefield", "A", "o2")
        host = _FakeHost({"o1": champ, "o2": sac})

        # Cannot target a creature being sacrificed
        with self.assertRaises(GameRuleError):
            validate_sacrifice_x_reanimate(host, SacrificeXReanimateRequest("A", "champ", ("sac",), ("sac",)))
        # Cannot activate graveyard self-return while on battlefield
        with self.assertRaises(GameRuleError):
            validate_graveyard_self_to_library_top(host, GraveyardSelfToLibraryTopRequest("A", "champ"))

    def test_p2_wire_gy_command_leadership_vacuum_rulings_empty_draws_and_tax(self) -> None:
        # Scryfall rulings (2019-08-23): draw a card even if target player controls no commanders.
        class _FakeState:
            def __init__(self) -> None:
                self.cards = {}
                self.players = {"A": object(), "B": object()}

            def active_seats(self) -> tuple[str, ...]:
                return ("A", "B")

        class _FakeHost:
            def __init__(self) -> None:
                self.state = _FakeState()
                self.drawn: list[tuple[str, int]] = []

            def draw(self, seat: str, count: int, **kwargs) -> list[str]:
                self.drawn.append((seat, count))
                return ["drawn_1"]

            def _log(self, *args, **kwargs) -> None:
                return None

        host = _FakeHost()
        res = resolve_player_commander_return(host, PlayerCommanderReturnRequest("A", "B", draw_count=1))
        self.assertFalse(res.fizzled)
        self.assertEqual((), res.returned_refs)
        self.assertEqual(("drawn_1",), res.drawn_refs)
        self.assertEqual([("A", 1)], host.drawn)

    def test_p2_wire_gy_command_mazemind_tome_ruling_left_battlefield(self) -> None:
        # Scryfall ruling (2020-06-23): if it leaves battlefield while on stack, do not exile / gain life.
        class _FakeCard:
            object_id = "o_tome"
            ref = "tome"
            zone = "graveyard"
            logical_object_id = "l_tome"

        class _FakeState:
            cards = {"o_tome": _FakeCard()}
            players = {"A": object()}

            def active_seats(self) -> tuple[str, ...]:
                return ("A",)

        class _FakeHost:
            state = _FakeState()

        res = resolve_counter_threshold_exile_and_gain_life(
            _FakeHost(),
            StateCounterThresholdExileTrigger("A", "tome", "l_tome", "page", 4, 4),
        )
        self.assertFalse(res.exiled)
        self.assertEqual(0, res.life_gained)

    def test_p2_wire_gy_command_capability_fragment_schema_valid(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"Fragment not present: {_FRAGMENT_PATH}")
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual("ready-to-wire", data["status"])
        self.assertEqual(6, len(data["cards"]))
        cap_ids = {c["id"] for c in data["capabilities"]}
        self.assertEqual(set(_CAP_DEPS), cap_ids)
        for cap in data["capabilities"]:
            self.assertEqual("ready-to-wire", cap["status"])
            self.assertEqual([], cap["blockers"])
            self.assertTrue(cap["tests"])
            for dep in cap["dependencies"]:
                self.assertIsNotNone(self.reg_with_caps.capability(dep))


if __name__ == "__main__":
    unittest.main()
