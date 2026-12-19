"""P1-14 unit and live-state tests for Master Warcraft (#130) and Invasion of Gobakhan // Lightshield Array (#121)."""

from __future__ import annotations

import json
import sqlite3
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

from common import ROOT
from quorune.errors import GameRuleError
from quorune.rules import invasion_of_gobakhan as gobakhan_rules
from quorune.rules import master_warcraft as warcraft_rules
from quorune.rules.opponent_block_control import RULES as OPPONENT_BLOCK_RULES_KEY
from quorune.semantic_choices import invasion_of_gobakhan as gobakhan_choices
from quorune.semantic_choices import master_warcraft as warcraft_choices
from quorune.turn_history import TurnHistory, TurnHistoryEvent


@dataclass
class _FakePlayer:
    seat: str
    in_game: bool = True
    stats: dict = field(default_factory=dict)


@dataclass
class _FakeCard:
    ref: str
    owner: str
    controller: str
    zone: str
    logical_object_id: str
    name: str
    types: tuple[str, ...] = ("creature",)
    face_down: bool = False
    is_card_object: bool = True
    counters: dict = field(default_factory=dict)
    annotations: dict = field(default_factory=dict)
    temporary_keywords: set = field(default_factory=set)


class _FakeState:
    def __init__(
        self,
        seats: tuple[str, ...] = ("p1", "p2", "p3"),
        *,
        step: str = "beginning_of_combat",
        turn_sequence: int = 3,
    ):
        self.players = {seat: _FakePlayer(seat) for seat in seats}
        self.cards: dict[str, _FakeCard] = {}
        self.step = step
        self.turn_sequence = turn_sequence
        self.turn_history = TurnHistory(turn_sequence=turn_sequence)
        self._seq = 0

    def active_seats(self) -> tuple[str, ...]:
        return tuple(s for s, p in self.players.items() if p.in_game)


class _FakeHost:
    def __init__(self, state: _FakeState):
        self.state = state
        self.logs: list[dict] = []

    def _next_zone_timestamp(self) -> int:
        self.state._seq += 1
        return self.state._seq

    def _log(self, actor: str, kind: str, message: str, payload: dict, *, changed_players=()):
        self.logs.append(
            {
                "actor": actor,
                "kind": kind,
                "message": message,
                "payload": payload,
                "changed_players": list(changed_players),
            }
        )

    def _move_card(self, card: _FakeCard, destination: str, *, reason: str = ""):
        card.zone = destination
        card.face_down = False
        self.state._seq += 1
        card.logical_object_id = f"{card.ref}:{destination}:{self.state._seq}"


def _make_attack_event(turn: int, seq: int, incarnation: str, actor: str = "p1") -> TurnHistoryEvent:
    del turn, seq
    return TurnHistoryEvent(
        kind="creature_attacked",
        actor=actor,
        object_incarnation=incarnation,
    )


class P1W2GobakhanWarcraftTests(unittest.TestCase):
    # ------------------------------------------------------------------
    # Master Warcraft (#130)
    # ------------------------------------------------------------------

    def test_p1_14_master_warcraft_templates_and_capabilities(self):
        self.assertEqual(
            warcraft_rules.cast_restriction_template(
                "Cast this spell only before attackers are declared."
            ),
            "only_before_attackers_are_declared",
        )
        self.assertIsNone(
            warcraft_rules.cast_restriction_template("Cast this spell only during combat.")
        )

        body = (
            "You choose which creatures attack this turn. "
            "You choose which creatures block this turn and how those creatures block."
        )
        compiled = warcraft_rules.template(body)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, "master-warcraft-combat-override-v1")
        self.assertIsNone(target_schema)
        self.assertEqual(
            warcraft_rules.node_capabilities(
                effects=effects,
                target_schema=target_schema,
                mechanic_ids=mechanics,
            ),
            warcraft_rules.DEPENDENCIES,
        )
        self.assertTrue(warcraft_rules.ENGINE_HOOKS)

    def test_p1_14_master_warcraft_cast_restriction_and_resolution_overrides(self):
        state = _FakeState(step="main1", turn_sequence=2)
        host = _FakeHost(state)

        for legal_step in ("upkeep", "draw", "main1", "beginning_of_combat"):
            state.step = legal_step
            self.assertTrue(warcraft_rules.can_cast_before_attackers_declared(state))
            self.assertEqual(warcraft_rules.cast_restriction_status(state), ("payable", None))
            warcraft_choices.assert_castable_now(state)

        result = warcraft_choices.resolve_master_warcraft(
            host, actor="p2", source_object_id="mw-1"
        )
        self.assertEqual(result["chooser"], "p2")
        self.assertEqual(warcraft_rules.attack_override_chooser(state, "p1"), "p2")
        self.assertEqual(warcraft_rules.block_override_chooser(state, "p1"), "p2")
        self.assertEqual(warcraft_rules.effective_block_chooser(state, "p3"), "p2")

        attack_offer = warcraft_choices.build_attack_override_offer(
            state,
            attacking_seat="p1",
            legal_candidate_refs=("c1", "c2"),
            required_refs=("c1",),
        )
        self.assertFalse(attack_offer["chooser_picks_defenders"])
        attack_sel = warcraft_choices.validate_attack_override_submission(
            state,
            chooser="p2",
            attacking_seat="p1",
            chosen_refs=["c1"],
            legal_candidate_refs=("c1", "c2"),
            required_refs=("c1",),
        )
        self.assertEqual(attack_sel.chosen_refs, ("c1",))

        block_offer = warcraft_choices.build_block_override_offer(
            state,
            defending_seat="p3",
            legal_blocks={"b1": ["c1", "c2"], "b2": ["c1"]},
        )
        self.assertFalse(block_offer["adds_forced_block_requirement"])
        block_sel = warcraft_choices.validate_block_override_submission(
            state,
            chooser="p2",
            defending_seat="p3",
            blocks={"b1": ["c1"], "b2": []},
            legal_blocks={"b1": ["c1", "c2"], "b2": ["c1"]},
        )
        self.assertEqual(block_sel.blocks, {"b1": ("c1",)})

        # Overrides expire automatically on the next turn
        state.turn_sequence += 1
        self.assertEqual(warcraft_rules.attack_override_chooser(state, "p1"), "p1")
        self.assertEqual(warcraft_rules.effective_block_chooser(state, "p3"), "p3")

    def test_p1_14_master_warcraft_rejects_late_cast_and_illegal_submissions(self):
        state = _FakeState(step="declare_attackers")
        host = _FakeHost(state)

        for illegal_step in (
            "declare_attackers",
            "declare_blockers",
            "combat_damage",
            "end_of_combat",
            "main2",
            "end",
            "cleanup",
        ):
            state.step = illegal_step
            self.assertFalse(warcraft_rules.can_cast_before_attackers_declared(state))
            self.assertEqual(
                warcraft_rules.cast_restriction_status(state),
                ("unavailable", "only_before_attackers_are_declared"),
            )
            with self.assertRaises(GameRuleError):
                warcraft_choices.assert_castable_now(state)

        warcraft_choices.resolve_master_warcraft(host, actor="p2", source_object_id="mw-2")

        # Wrong chooser
        with self.assertRaises(GameRuleError):
            warcraft_choices.validate_attack_override_submission(
                state,
                chooser="p1",
                attacking_seat="p1",
                chosen_refs=["c1"],
                legal_candidate_refs=("c1",),
            )
        # Chooser cannot assign defenders
        with self.assertRaises(GameRuleError):
            warcraft_choices.validate_attack_override_submission(
                state,
                chooser="p2",
                attacking_seat="p1",
                chosen_refs=["c1"],
                legal_candidate_refs=("c1",),
                defender_assignments={"c1": "p3"},
            )
        # Missing required attacker
        with self.assertRaises(GameRuleError):
            warcraft_choices.validate_attack_override_submission(
                state,
                chooser="p2",
                attacking_seat="p1",
                chosen_refs=[],
                legal_candidate_refs=("c1",),
                required_refs=("c1",),
            )
        # Illegal blocker edge
        with self.assertRaises(GameRuleError):
            warcraft_choices.validate_block_override_submission(
                state,
                chooser="p2",
                defending_seat="p3",
                blocks={"b1": ["c99"]},
                legal_blocks={"b1": ["c1"]},
            )

    def test_p1_14_master_warcraft_timestamp_precedence_with_opponent_block_control(self):
        state = _FakeState(step="main1", turn_sequence=4)
        host = _FakeHost(state)

        # Earlier opponent_block_control by p3
        state.players["p1"].stats[OPPONENT_BLOCK_RULES_KEY] = [
            {
                "schema_version": 1,
                "turn_sequence": 4,
                "chooser": "p3",
                "timestamp": host._next_zone_timestamp(),
            }
        ]
        self.assertEqual(warcraft_rules.effective_block_chooser(state, "p1"), "p3")

        # Later Master Warcraft by p2 supersedes p3
        warcraft_choices.resolve_master_warcraft(host, actor="p2", source_object_id="mw-late")
        self.assertEqual(warcraft_rules.effective_block_chooser(state, "p1"), "p2")

        # Even later opponent_block_control by p3 supersedes p2
        state.players["p1"].stats[OPPONENT_BLOCK_RULES_KEY].append(
            {
                "schema_version": 1,
                "turn_sequence": 4,
                "chooser": "p3",
                "timestamp": host._next_zone_timestamp(),
            }
        )
        self.assertEqual(warcraft_rules.effective_block_chooser(state, "p1"), "p3")

    def test_p1_14_master_warcraft_multiplayer_override_and_eliminated_chooser(self):
        state = _FakeState(seats=("p1", "p2", "p3"), step="main1", turn_sequence=5)
        host = _FakeHost(state)

        warcraft_choices.resolve_master_warcraft(host, actor="p2", source_object_id="mw-a")
        warcraft_choices.resolve_master_warcraft(host, actor="p3", source_object_id="mw-b")
        self.assertEqual(warcraft_rules.attack_override_chooser(state, "p1"), "p3")

        # Eliminating p3 falls back to the earlier still-active chooser p2
        state.players["p3"].in_game = False
        self.assertEqual(warcraft_rules.attack_override_chooser(state, "p1"), "p2")
        self.assertEqual(warcraft_rules.effective_block_chooser(state, "p1"), "p2")

    def test_p1_14_master_warcraft_override_record_roundtrip(self):
        entry = warcraft_rules.CombatControllerOverride(
            schema_version=1,
            scope="attack",
            turn_sequence=2,
            chooser="p2",
            timestamp=17,
            source_object_id="mw-obj",
        )
        rebuilt = warcraft_rules.CombatControllerOverride.from_dict(entry.to_dict())
        self.assertEqual(rebuilt, entry)

        bad = entry.to_dict()
        bad["extra"] = True
        with self.assertRaises(ValueError):
            warcraft_rules.CombatControllerOverride.from_dict(bad)

    # ------------------------------------------------------------------
    # Invasion of Gobakhan // Lightshield Array (#121)
    # ------------------------------------------------------------------

    def test_p1_14_gobakhan_templates_and_capabilities(self):
        etb = gobakhan_rules.look_at_opponent_hand_exile_tax_template(
            "When this Siege enters, look at target opponent's hand. "
            "You may exile a nonland card from it. For as long as that card remains "
            "exiled, its owner may play it. A spell cast this way costs {2} more to cast."
        )
        self.assertIsNotNone(etb)
        self.assertEqual(
            gobakhan_rules.etb_node_capabilities(
                effects=etb[1], target_schema=etb[2], mechanic_ids=etb[3]
            ),
            gobakhan_rules.ETB_DEPENDENCIES,
        )

        end_step = gobakhan_rules.lightshield_end_step_counters_template(
            "At the beginning of your end step, put a +1/+1 counter on each creature that attacked this turn."
        )
        self.assertIsNotNone(end_step)
        self.assertEqual(
            gobakhan_rules.end_step_node_capabilities(
                effects=end_step[1], target_schema=end_step[2], mechanic_ids=end_step[3]
            ),
            gobakhan_rules.END_STEP_DEPENDENCIES,
        )

        sac = gobakhan_rules.lightshield_sacrifice_protection_template(
            "Sacrifice this enchantment: Creatures you control gain hexproof and indestructible until end of turn."
        )
        self.assertIsNotNone(sac)
        self.assertEqual(
            gobakhan_rules.sac_protection_node_capabilities(
                effects=sac[1], target_schema=sac[2], mechanic_ids=sac[3]
            ),
            gobakhan_rules.SAC_PROTECTION_DEPENDENCIES,
        )
        self.assertTrue(gobakhan_rules.ENGINE_HOOKS)

    def test_p1_14_gobakhan_hand_exile_applies_permission_and_tax(self):
        state = _FakeState()
        host = _FakeHost(state)
        bolt = _FakeCard("h1", "p2", "p2", "hand", "h1:hand:1", "Lightning Bolt", ("instant",))
        plains = _FakeCard("h2", "p2", "p2", "hand", "h2:hand:1", "Plains", ("land",))
        state.cards = {"h1": bolt, "h2": plains}

        result = gobakhan_choices.apply_gobakhan_hand_exile(
            host,
            controller="p1",
            target_opponent="p2",
            selected_ref="h1",
        )
        self.assertEqual(result.exiled_ref, "h1")
        self.assertEqual(result.tax_generic, 2)
        self.assertEqual(bolt.zone, "exile")
        self.assertIsNotNone(gobakhan_rules.gobakhan_exile_play_permission(bolt, "p2"))
        self.assertIsNone(gobakhan_rules.gobakhan_exile_play_permission(bolt, "p1"))
        self.assertEqual(gobakhan_rules.gobakhan_exile_cast_tax(bolt, "p2", as_spell=True), 2)
        self.assertEqual(gobakhan_rules.gobakhan_exile_cast_tax(bolt, "p2", as_spell=False), 0)

    def test_p1_14_gobakhan_hand_reveal_privacy_and_optional_decline(self):
        state = _FakeState()
        host = _FakeHost(state)
        secret = _FakeCard("h1", "p2", "p2", "hand", "h1:hand:1", "Wrath of God", ("sorcery",))
        plains = _FakeCard("h2", "p2", "p2", "hand", "h2:hand:1", "Plains", ("land",))
        state.cards = {"h1": secret, "h2": plains}

        offer = gobakhan_choices.build_hand_exile_offer(
            controller="p1", target_opponent="p2", hand_cards=[secret, plains]
        )
        self.assertEqual(offer["private_to"], ["p1"])
        self.assertEqual(offer["eligible_refs"], ["h1"])
        self.assertTrue(offer["optional"])

        declined = gobakhan_choices.apply_gobakhan_hand_exile(
            host, controller="p1", target_opponent="p2", selected_ref=None
        )
        self.assertIsNone(declined.exiled_ref)
        self.assertEqual(secret.zone, "hand")
        # Public log must not leak unchosen hand card refs
        self.assertNotIn("h1", json.dumps(host.logs[-1]["payload"]))
        self.assertNotIn("p3", host.logs[-1]["changed_players"])

    def test_p1_14_gobakhan_exile_permission_tax_and_zone_change_invalidation(self):
        card = _FakeCard("x1", "p2", "p2", "exile", "x1:exile:10", "Counterspell", ("instant",))
        gobakhan_rules.grant_gobakhan_exile_play(card, exiled_by="p1")
        self.assertEqual(gobakhan_rules.gobakhan_exile_cast_tax(card, "p2"), 2)

        # Blink/new incarnation invalidates old permission (CR 400.7)
        card.logical_object_id = "x1:exile:99"
        self.assertIsNone(gobakhan_rules.gobakhan_exile_play_permission(card, "p2"))
        self.assertEqual(gobakhan_rules.gobakhan_exile_cast_tax(card, "p2"), 0)

    def test_p1_14_gobakhan_rejects_land_self_target_and_invalid_permission(self):
        state = _FakeState()
        host = _FakeHost(state)
        plains = _FakeCard("h2", "p2", "p2", "hand", "h2:hand:1", "Plains", ("land",))
        state.cards = {"h2": plains}

        with self.assertRaises(GameRuleError):
            gobakhan_choices.apply_gobakhan_hand_exile(
                host, controller="p1", target_opponent="p1", selected_ref=None
            )
        with self.assertRaises(GameRuleError):
            gobakhan_choices.apply_gobakhan_hand_exile(
                host, controller="p1", target_opponent="p2", selected_ref="h2"
            )
        with self.assertRaises(ValueError):
            gobakhan_rules.grant_gobakhan_exile_play(plains, exiled_by="p1")

    def test_p1_14_gobakhan_permission_record_roundtrip(self):
        perm = gobakhan_rules.GobakhanTaxedExilePermission(
            schema_version=1,
            owner="p2",
            logical_object_id="c1:exile:5",
            exiled_by="p1",
            tax_generic=2,
        )
        self.assertEqual(gobakhan_rules.GobakhanTaxedExilePermission.from_dict(perm.to_dict()), perm)
        bad = perm.to_dict()
        bad["tax_generic"] = 1
        with self.assertRaises(ValueError):
            gobakhan_rules.GobakhanTaxedExilePermission.from_dict(bad)

    def test_p1_14_lightshield_end_step_counters_respects_cr_400_7(self):
        state = _FakeState(turn_sequence=7)
        host = _FakeHost(state)

        attacker = _FakeCard("a1", "p1", "p1", "battlefield", "a1:bf:1", "Knight", ("creature",))
        blinked = _FakeCard("a2", "p1", "p1", "battlefield", "a2:bf:2", "Blinked", ("creature",))
        stay_home = _FakeCard("a3", "p1", "p1", "battlefield", "a3:bf:1", "Wall", ("creature",))
        state.cards = {"a1": attacker, "a2": blinked, "a3": stay_home}

        state.turn_history = TurnHistory(
            turn_sequence=7,
            events=[
                _make_attack_event(7, 1, "a1:bf:1"),
                _make_attack_event(7, 2, "a2:bf:1"),  # old incarnation before blink
            ],
        )
        affected = gobakhan_choices.apply_lightshield_end_step_counters(host, controller="p1")
        self.assertEqual(affected, ("a1",))
        self.assertEqual(attacker.counters.get("+1/+1"), 1)
        self.assertEqual(blinked.counters.get("+1/+1", 0), 0)
        self.assertEqual(stay_home.counters.get("+1/+1", 0), 0)

    def test_p1_14_lightshield_end_step_no_attackers_places_zero_counters(self):
        state = _FakeState(turn_sequence=8)
        host = _FakeHost(state)
        c1 = _FakeCard("a1", "p1", "p1", "battlefield", "a1:bf:1", "Bear", ("creature",))
        state.cards = {"a1": c1}
        self.assertEqual(gobakhan_choices.apply_lightshield_end_step_counters(host, controller="p1"), ())
        self.assertEqual(c1.counters, {})

    def test_p1_14_lightshield_sacrifice_grants_hexproof_and_indestructible_only_to_controller(self):
        state = _FakeState()
        host = _FakeHost(state)
        array = _FakeCard(
            "e1", "p1", "p1", "battlefield", "e1:bf:1", "Lightshield Array", ("enchantment",)
        )
        own_c = _FakeCard("c1", "p1", "p1", "battlefield", "c1:bf:1", "Own", ("creature",))
        opp_c = _FakeCard("c2", "p2", "p2", "battlefield", "c2:bf:1", "Opp", ("creature",))
        own_art = _FakeCard("r1", "p1", "p1", "battlefield", "r1:bf:1", "Rock", ("artifact",))
        state.cards = {"e1": array, "c1": own_c, "c2": opp_c, "r1": own_art}

        affected = gobakhan_choices.apply_lightshield_sacrifice_protection(
            host, controller="p1", source_ref="e1"
        )
        self.assertEqual(array.zone, "graveyard")
        self.assertEqual(affected, ("c1",))
        self.assertTrue({"hexproof", "indestructible"} <= own_c.temporary_keywords)
        self.assertFalse(opp_c.temporary_keywords)
        self.assertFalse(own_art.temporary_keywords)

    def test_p1_14_lightshield_sacrifice_rejects_wrong_controller_or_zone(self):
        state = _FakeState()
        host = _FakeHost(state)
        array = _FakeCard(
            "e1", "p1", "p1", "battlefield", "e1:bf:1", "Lightshield Array", ("enchantment",)
        )
        state.cards = {"e1": array}

        with self.assertRaises(GameRuleError):
            gobakhan_choices.apply_lightshield_sacrifice_protection(
                host, controller="p2", source_ref="e1"
            )
        array.zone = "graveyard"
        with self.assertRaises(GameRuleError):
            gobakhan_choices.apply_lightshield_sacrifice_protection(
                host, controller="p1", source_ref="e1"
            )

    def test_p1_14_capability_fragment_and_candidate_db_match(self):
        from quorune.rules.capabilities import load_default_capability_registry

        registry = load_default_capability_registry()
        expected_ids = (
            warcraft_rules.CAPABILITY,
            gobakhan_rules.ETB_CAPABILITY,
            gobakhan_rules.END_STEP_CAPABILITY,
            gobakhan_rules.SAC_PROTECTION_CAPABILITY,
        )
        for cap_id in expected_ids:
            self.assertIsNotNone(registry.capability(cap_id), cap_id)

        db_path = Path(
            r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
        )
        if db_path.exists():
            conn = sqlite3.connect(db_path)
            try:
                mw_text = conn.execute(
                    "SELECT oracle_text FROM cards WHERE name = ?", ("Master Warcraft",)
                ).fetchone()[0]
                lines = [ln.strip() for ln in mw_text.splitlines() if ln.strip()]
                self.assertEqual(
                    warcraft_rules.cast_restriction_template(lines[0]),
                    "only_before_attackers_are_declared",
                )
                self.assertIsNotNone(warcraft_rules.template(" ".join(lines[1:])))

                faces = json.loads(
                    conn.execute(
                        "SELECT faces_json FROM cards WHERE name LIKE ?",
                        ("Invasion of Gobakhan%",),
                    ).fetchone()[0]
                )
                self.assertEqual(int(faces[0]["defense"]), gobakhan_rules.FRONT_DEFENSE)
                back_lines = [ln.strip() for ln in faces[1]["oracle_text"].splitlines() if ln.strip()]
                self.assertIsNotNone(gobakhan_rules.lightshield_end_step_counters_template(back_lines[0]))
                self.assertIsNotNone(gobakhan_rules.lightshield_sacrifice_protection_template(back_lines[1]))
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
