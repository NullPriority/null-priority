"""B3 Wave 1 focused tests for CR 506.2b, 506.3, 506.3g, 508.4, 508.4b, and 508.7e."""

from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace
import unittest

from quorune.block_transition_engine_adapter import commit_engine_put_blocking
from quorune.combat_relationship_state import (
    AttackDeclarationAssignment,
    BlockDeclarationAssignment,
    CombatRelationshipStateError,
    eligible_combat_role,
    eligible_combat_types,
    reselect_attack,
)
from quorune.engine import CommanderEngine
from quorune.model import CombatState
from quorune.rules.attacking_card_entry import (
    AttackingEntryRecipient,
    apply_attacking_entry_move,
    attacking_choice_candidates,
    commit_attacking_entry,
    existing_attacker_choice,
)
from quorune.rules.influence import influence_at_turn_start
from quorune.rules.team_combat import TeamCombat
from tests.engine_card_fixture_support import make_combat_card_ns


def _card(
    object_id: str,
    controller: str,
    *,
    zone: str = "battlefield",
    ref: str | None = None,
    logical_object_id: str | None = None,
    attacking: str | None = None,
    blocking: str | None = None,
    phased_out: bool = False,
    battle_protector: str | None = None,
):
    return make_combat_card_ns(
        object_id,
        controller,
        zone=zone,
        ref=ref,
        logical_object_id=logical_object_id,
        attacking=attacking,
        blocking=blocking,
        phased_out=phased_out,
        include_face_down=True,
        include_battle_protector=True,
        battle_protector=battle_protector,
    )


def _host(
    cards: dict[str, object],
    combat: CombatState,
    *,
    seats: tuple[str, ...] = ("A", "B", "C", "D"),
    active_seats: tuple[str, ...] | None = None,
    active_player: str = "A",
    step: str = "declare_attackers",
    types_by_id: dict[str, tuple[str, ...]] | None = None,
    config=None,
    influence_snapshot=None,
):
    live = seats if active_seats is None else active_seats
    types_by_id = types_by_id or {}
    events: list[tuple[str, dict]] = []

    def _type_parts(card_or_line):
        if isinstance(card_or_line, str):
            line = card_or_line.lower()
            parts = {
                t for t in ("creature", "planeswalker", "battle", "artifact", "enchantment", "land")
                if t in line
            }
            return parts, set(), set()
        return set(types_by_id.get(card_or_line.object_id, ("creature",))), set(), set()

    def _effective_card_data(card):
        card_types = types_by_id.get(card.object_id, ("creature",))
        return {"type_line": " ".join(t.title() for t in card_types), "ability_fragments": ()}

    state = SimpleNamespace(
        phase="combat",
        step=step,
        active_player=active_player,
        turn_sequence=1,
        priority_epoch=1,
        turn_order=list(seats),
        players={
            seat: SimpleNamespace(
                in_game=(seat in live),
                team=None,
                zones={"battlefield": [oid for oid, c in cards.items() if c.zone == "battlefield" and c.controller == seat], "command": []},
            )
            for seat in seats
        },
        cards=cards,
        combat=combat,
        teams=None,
        config=config or SimpleNamespace(format_name="commander", giant_teams=None, multiplayer=None),
        influence_snapshot=influence_snapshot,
    )

    host = SimpleNamespace(
        state=state,
        active_seats=live,
        seats=seats,
        _type_parts=_type_parts,
        _effective_type_parts=_type_parts,
        _effective_card_data=_effective_card_data,
        _semantic_event_sources=lambda zones=None: (),
        _dispatch_semantic_event=lambda name, ctx, **kw: (events.append((name, ctx)) or []),
        _next_ref=lambda prefix: f"{prefix}:1",
        _stable_runtime_id=lambda kind, ref: f"{kind}:{ref}",
        _recorded_events=events,
        transaction=lambda: nullcontext(),
        _combat_damage_target_exists=lambda target, attacker_id=None: (
            target in live or any(c.ref == target and c.zone == "battlefield" for c in cards.values())
        ),
    )
    host._attack_permanent = lambda value: CommanderEngine._attack_permanent(host, value)
    host._attack_target_details = lambda attacker, value: CommanderEngine._attack_target_details(host, attacker, value)
    host._defending_player_for_attacker = lambda oid, target: (
        target if target in live else (host._attack_target_details(cards[oid].controller, target) or {}).get("defending_player")
    )
    return host


class B3Wave1CombatRoleTests(unittest.TestCase):
    def test_b3_506_2b_shared_team_turns_assign_attacking_and_defending_teams(self):
        cfg = SimpleNamespace(
            format_name="two_headed_giant",
            giant_teams={"A": "red", "B": "red", "C": "blue", "D": "blue"},
            giant_order=(("A", "B"), ("C", "D")),
            multiplayer=None,
        )
        host = _host({}, CombatState(), seats=("A", "B", "C", "D"), active_player="A", config=cfg)
        sides = TeamCombat.read(host)
        self.assertTrue(sides.shared)
        self.assertEqual(("A", "B"), sides.attacking)
        self.assertEqual(("C", "D"), sides.defending)
        # Rotating active seat within the same team preserves attacking/defending teams.
        host.state.active_player = "B"
        sides_b = TeamCombat.read(host)
        self.assertEqual(("A", "B"), sides_b.attacking)
        self.assertEqual(("C", "D"), sides_b.defending)
        # Switching to the opposing team flips attacking and defending teams.
        host.state.active_player = "C"
        sides_c = TeamCombat.read(host)
        self.assertEqual(("C", "D"), sides_c.attacking)
        self.assertEqual(("A", "B"), sides_c.defending)
        # Contrary: non-shared ordinary FFA has only active player attacking.
        ffa_host = _host({}, CombatState(), seats=("A", "B", "C", "D"), active_player="A")
        ffa_sides = TeamCombat.read(ffa_host)
        self.assertFalse(ffa_sides.shared)
        self.assertEqual(("A",), ffa_sides.attacking)
        self.assertEqual(("B", "C", "D"), ffa_sides.defending)

    def test_b3_506_3_only_creatures_attack_or_block_and_valid_destinations(self):
        creature = _card("cre", "A")
        artifact = _card("art", "A")
        pw = _card("pw", "B")
        battle = _card("bat", "A", battle_protector="B")
        land = _card("lnd", "B")
        cards = {c.object_id: c for c in (creature, artifact, pw, battle, land)}
        types = {
            "cre": ("creature",),
            "art": ("artifact",),
            "pw": ("planeswalker",),
            "bat": ("battle",),
            "lnd": ("land",),
        }
        host = _host(cards, CombatState(), types_by_id=types)
        self.assertTrue(eligible_combat_role(host, creature))
        self.assertFalse(eligible_combat_role(host, artifact))
        self.assertFalse(eligible_combat_role(host, pw))
        self.assertFalse(eligible_combat_role(host, battle))
        # Valid attack destinations: defending player, planeswalker controlled by defender, battle protected by defender.
        self.assertEqual("player", host._attack_target_details("A", "B")["kind"])
        self.assertEqual("planeswalker", host._attack_target_details("A", "C:pw")["kind"])
        self.assertEqual("battle", host._attack_target_details("A", "C:bat")["kind"])
        # Contrary: non-player/PW/battle permanent cannot be attacked, and attacker cannot attack self.
        self.assertIsNone(host._attack_target_details("A", "C:lnd"))
        self.assertIsNone(host._attack_target_details("A", "A"))

    def test_b3_506_3g_effect_cannot_make_battle_attacking_or_blocking(self):
        combat = CombatState(
            attackers={"atk": "B"},
            attack_target_context={"atk": {"target": "B", "kind": "player", "defending_player": "B"}},
        )
        atk = _card("atk", "A", attacking="B")
        cre_a = _card("cre_a", "A")
        bat_cre_a = _card("bat_cre_a", "A", battle_protector="B")
        bat_cre_b = _card("bat_cre_b", "B", battle_protector="A")
        cre_b = _card("cre_b", "B")
        cards = {c.object_id: c for c in (atk, cre_a, bat_cre_a, bat_cre_b, cre_b)}
        types = {
            "atk": ("creature",),
            "cre_a": ("creature",),
            "bat_cre_a": ("battle", "creature"),
            "bat_cre_b": ("battle", "creature"),
            "cre_b": ("creature",),
        }
        host = _host(cards, combat, step="declare_blockers", types_by_id=types)
        self.assertFalse(eligible_combat_types(host, "Battle Creature"))
        self.assertTrue(eligible_combat_types(host, "Artifact Creature"))

        # Contrary: battle-creature cannot become attacking via effect; normal creature can.
        commit_attacking_entry(host, bat_cre_a, AttackingEntryRecipient("B", None))
        self.assertNotIn("bat_cre_a", combat.attackers)
        self.assertIsNone(bat_cre_a.attacking)
        commit_attacking_entry(host, cre_a, AttackingEntryRecipient("B", None))
        self.assertEqual("B", combat.attackers["cre_a"])

        # Contrary: battle-creature cannot become blocking via effect; normal creature can.
        res_battle = commit_engine_put_blocking(
            host, controller="B", assignments=(BlockDeclarationAssignment("bat_cre_b", "atk"),), trigger_batch=[]
        )
        self.assertEqual((), res_battle)
        self.assertIsNone(bat_cre_b.blocking)
        res_cre = commit_engine_put_blocking(
            host, controller="B", assignments=(BlockDeclarationAssignment("cre_b", "atk"),), trigger_batch=[]
        )
        self.assertEqual((BlockDeclarationAssignment("cre_b", "atk"),), res_cre)
        self.assertEqual("atk", cre_b.blocking)

    def test_b3_508_4_existing_creature_choice_and_never_triggers_attacks(self):
        pw_b = _card("pw_b", "B")
        bat_c = _card("bat_c", "A", battle_protector="C")
        cre = _card("cre", "A")
        cards = {c.object_id: c for c in (pw_b, bat_c, cre)}
        types = {"pw_b": ("planeswalker",), "bat_c": ("battle",), "cre": ("creature",)}
        combat = CombatState()
        host = _host(cards, combat, seats=("A", "B", "C"), types_by_id=types)

        # Open choice offers all defending players, their planeswalkers, and battles they protect.
        choice = existing_attacker_choice(cre)
        rows = [
            SimpleNamespace(ref="C:pw_b", zone="battlefield", types=("planeswalker",), logical_object_id=pw_b.logical_object_id),
            SimpleNamespace(ref="C:bat_c", zone="battlefield", types=("battle",), logical_object_id=bat_c.logical_object_id),
            SimpleNamespace(ref="C:cre", zone="battlefield", types=("creature",), logical_object_id=cre.logical_object_id),
        ]
        candidates = attacking_choice_candidates(host, "A", choice, rows)
        self.assertEqual(("B", "C", "C:bat_c", "C:pw_b"), candidates)

        # Apply chosen permanent destination: becomes attacking without firing creature.attacks ("never attacked").
        selected = {
            **choice["attacking_card_entry"],
            "attacking_entry": {"schema_version": 1, "recipient": AttackingEntryRecipient("C:pw_b", pw_b.logical_object_id).to_dict()},
        }
        moved = apply_attacking_entry_move(host, selected, actor="A", reason="effect")
        self.assertIs(cre, moved)
        self.assertEqual("C:pw_b", combat.attackers["cre"])
        self.assertEqual("C:pw_b", cre.attacking)
        self.assertEqual("B", combat.attack_target_context["cre"]["defending_player"])
        self.assertFalse(any(name == "creature.attacks" for name, _ in host._recorded_events))

        # Contrary: fixed recipient yields no open choice candidates.
        fixed = existing_attacker_choice(cre, AttackingEntryRecipient("B", None))
        self.assertEqual((), attacking_choice_candidates(host, "A", fixed, rows))

    def test_b3_508_4b_specified_destination_revalidated_at_resolution(self):
        # 1) Specified player no longer in game -> creature does not become attacking.
        c1 = _card("c1", "A")
        h1 = _host({"c1": c1}, CombatState(), seats=("A", "B", "C"), active_seats=("A", "C"))
        commit_attacking_entry(h1, c1, AttackingEntryRecipient("B", None))
        self.assertNotIn("c1", h1.state.combat.attackers)

        # 2) Planeswalker left battlefield -> does not become attacking.
        c2 = _card("c2", "A")
        pw_gone = _card("pw", "B", zone="graveyard")
        h2 = _host({"c2": c2, "pw": pw_gone}, CombatState(), seats=("A", "B"), types_by_id={"c2": ("creature",), "pw": ("planeswalker",)})
        commit_attacking_entry(h2, c2, AttackingEntryRecipient("C:pw", pw_gone.logical_object_id))
        self.assertNotIn("c2", h2.state.combat.attackers)

        # 3) Permanent lost planeswalker type -> does not become attacking.
        c3 = _card("c3", "A")
        pw_art = _card("pw", "B")
        h3 = _host({"c3": c3, "pw": pw_art}, CombatState(), seats=("A", "B"), types_by_id={"c3": ("creature",), "pw": ("artifact",)})
        commit_attacking_entry(h3, c3, AttackingEntryRecipient("C:pw", pw_art.logical_object_id))
        self.assertNotIn("c3", h3.state.combat.attackers)

        # 4) Planeswalker now controlled by attacking player -> does not become attacking.
        c4 = _card("c4", "A")
        pw_stolen = _card("pw", "A")
        h4 = _host({"c4": c4, "pw": pw_stolen}, CombatState(), seats=("A", "B"), types_by_id={"c4": ("creature",), "pw": ("planeswalker",)})
        commit_attacking_entry(h4, c4, AttackingEntryRecipient("C:pw", pw_stolen.logical_object_id))
        self.assertNotIn("c4", h4.state.combat.attackers)

        # 5) Battle now protected by attacking player -> does not become attacking.
        c5 = _card("c5", "A")
        bat_flipped = _card("bat", "B", battle_protector="A")
        h5 = _host({"c5": c5, "bat": bat_flipped}, CombatState(), seats=("A", "B"), types_by_id={"c5": ("creature",), "bat": ("battle",)})
        commit_attacking_entry(h5, c5, AttackingEntryRecipient("C:bat", bat_flipped.logical_object_id))
        self.assertNotIn("c5", h5.state.combat.attackers)

        # Positive control: live defending planeswalker succeeds.
        c_ok = _card("c_ok", "A")
        pw_ok = _card("pw", "B")
        h_ok = _host({"c_ok": c_ok, "pw": pw_ok}, CombatState(), seats=("A", "B"), types_by_id={"c_ok": ("creature",), "pw": ("planeswalker",)})
        commit_attacking_entry(h_ok, c_ok, AttackingEntryRecipient("C:pw", pw_ok.logical_object_id))
        self.assertEqual("C:pw", h_ok.state.combat.attackers["c_ok"])

    def test_b3_508_7e_reselection_enforces_limited_range_of_influence(self):
        # 5-player ring A-B-C-D-E with radius 1: A reaches {E, A, B}; C and D are out of range.
        seats = ("A", "B", "C", "D", "E")
        ring = influence_at_turn_start(seats, 1)
        atk = _card("atk", "A", attacking="B")
        pw_in = _card("pw_in", "E")
        pw_out = _card("pw_out", "C")
        bat_in = _card("bat_in", "A", battle_protector="E")
        bat_out = _card("bat_out", "A", battle_protector="C")
        cards = {c.object_id: c for c in (atk, pw_in, pw_out, bat_in, bat_out)}
        types = {
            "atk": ("creature",),
            "pw_in": ("planeswalker",),
            "pw_out": ("planeswalker",),
            "bat_in": ("battle",),
            "bat_out": ("battle",),
        }
        combat = CombatState(
            attackers={"atk": "B"},
            attack_target_context={"atk": {"target": "B", "kind": "player", "defending_player": "B"}},
        )
        host = _host(cards, combat, seats=seats, types_by_id=types, influence_snapshot=ring)

        # Out-of-range player, planeswalker, and battle (even controlled by A!) are rejected.
        for bad in (
            AttackDeclarationAssignment("atk", "C", "player", "C"),
            AttackDeclarationAssignment("atk", "C:pw_out", "planeswalker", "C", pw_out.logical_object_id),
            AttackDeclarationAssignment("atk", "C:bat_out", "battle", "C", bat_out.logical_object_id),
        ):
            with self.subTest(bad=bad.target), self.assertRaises(CombatRelationshipStateError):
                reselect_attack(host, bad, attacker_logical_id=atk.logical_object_id, actor="B", effect_controller="B")
        self.assertEqual("B", combat.attackers["atk"])

        # In-range player, planeswalker, and battle succeed.
        for good in (
            AttackDeclarationAssignment("atk", "E", "player", "E"),
            AttackDeclarationAssignment("atk", "C:pw_in", "planeswalker", "E", pw_in.logical_object_id),
            AttackDeclarationAssignment("atk", "C:bat_in", "battle", "E", bat_in.logical_object_id),
        ):
            with self.subTest(good=good.target):
                reselect_attack(host, good, attacker_logical_id=atk.logical_object_id, actor="B", effect_controller="B")
                self.assertEqual(good.target, combat.attackers["atk"])


if __name__ == "__main__":
    unittest.main()
