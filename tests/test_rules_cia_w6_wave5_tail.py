"""Wave 5 tail conformance tests for worker CIa-w6 (CR 100-123).

Covers positive, negative, interaction, and replay behavior for:
- CR 101.4d: APNAP order restarts for all outstanding choices when a nonactive
  player's choice causes the active player or an earlier nonactive player to choose.
- CR 108.3b: Owner of a card outside the game (involved game > sideboard starter > legal owner).
- CR 108.5: Nontraditional Magic cards can't start in non-command zones or enter
  from outside the game (except dungeon cards).
- CR 109.4a: Controller of a mana ability is determined as though it were on the stack.
- CR 113.6p: Abilities of emblems, plane cards, vanguard cards, scheme cards, and
  conspiracy cards function in the command zone.
- CR 116.2e: Circling Vultures discard special action may be taken any time the
  player has priority.
- CR 122.9: Activated ability putting its counters on another object when sacrificing
  it is a cost places the same number of each kind from the paid-source snapshot
  rather than moving counters.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import assert_fixture_replays, load_assets, make_rules_fixture_session, make_session
from quorune.deck import DeckLoader, MatchPool, _construction_issue
from quorune.emblems import commit_emblem_creation, prepare_emblem_creation
from quorune.errors import GameRuleError
from quorune.maximum_hand_size import effective_maximum_hand_size
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem, TurnEntry
from quorune.object_query import variant_controller
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.rules.action_catalog import _granted_actions, commit_granted_special
from quorune.semantic_runtime.action_permissions import GrantedKind, GrantedSpecial
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup
from quorune.vanguard import Avatar, VanguardTable
from quorune.zone_object_state import outside_entry_allowed
from quorune.zone_transition_model import _validate_outside_entry
from quorune.zone_trigger_events import ZoneTransitionKind
from native_database_fixture import native_database_teardown


class RulesCiaW6ApnapRestartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets = load_assets()
        cls.addClassCleanup(cls.assets[0].close)

    def _issue(self, players, **extra):
        session = make_rules_fixture_session(*self.assets, seed=20261219, players=4)
        session.state.active_player = "A"
        item = StackItem("w6-apnap", "S-w6-apnap", "spell", "B", "Choose", visibility=list("ABCD"))
        session.state.stack.append(item)
        session.engine._issue_apnap_choice(
            effect={
                "op": "choose_cards_apnap",
                "players": list(players),
                "count": 1,
                "zone": "hand",
                "then": "discard",
                **extra,
            },
            continuation={"stack_ref": item.ref, "effects": [], "destination": None, "note": "cr101.4d"},
        )
        session.initial_checkpoint = checkpoint_envelope(session.state)
        return session

    def _pick(self, session, actor, value=None, *, ok=True):
        self.assertEqual([actor], session.state.pending_decision.actors)
        ctx = session.state.pending_decision.payload_by_actor[actor]
        value = ctx["options"][0] if value is None else value
        before = authoritative_state_hash(session.state)
        result = session.act("pilot:" + actor, {"a": "choose", "cs": [value]})
        self.assertEqual(ok, result.ok, result.summary)
        if not ok:
            self.assertEqual(before, authoritative_state_hash(session.state))
        return value

    def test_cia_w6_cr101_4d_restarts_for_earlier_nonactive_and_active_seats(self):
        # Positive + Interaction: C's choice triggers B (earlier nonactive) before D chooses;
        # B's follow-up triggers A (active) before D chooses, restarting APNAP each time.
        rows = [
            {"id": "a1", "seat": "A"},
            {"id": "b1", "seat": "B"},
            {"id": "c1", "seat": "C"},
            {"id": "d1", "seat": "D"},
            {"id": "b2", "seat": "B", "after": "c1"},
            {"id": "a2", "seat": "A", "after": "b2"},
        ]
        game = self._issue("ABCD", discard_obligations=rows)
        a_first = self._pick(game, "A")
        b_first = self._pick(game, "B")
        # Privacy: nonactive seat C must not observe hidden prior choices.
        c_ctx = game.packet("pilot:C", full=True)["decision"]["ctx"]
        self.assertNotIn(a_first, json.dumps(c_ctx))
        self.assertNotIn(b_first, json.dumps(c_ctx))
        self.assertEqual({}, c_ctx["prior_public_choices"])
        self._pick(game, "C")
        # Restart to earlier nonactive seat B before outstanding seat D.
        self._pick(game, "B", b_first, ok=False)  # Negative: cannot re-pick already chosen card
        self._pick(game, "B")
        # Restart to active seat A before outstanding seat D.
        self._pick(game, "A", a_first, ok=False)  # Negative: cannot re-pick already chosen card
        self._pick(game, "A")
        # Only after earlier seats resolve does D make its outstanding choice.
        self._pick(game, "D")
        self.assertEqual(2, len(game.state.players["A"].zones["graveyard"]))
        self.assertEqual(2, len(game.state.players["B"].zones["graveyard"]))
        self.assertEqual(1, len(game.state.players["C"].zones["graveyard"]))
        self.assertEqual(1, len(game.state.players["D"].zones["graveyard"]))
        assert_fixture_replays(self, game, self.assets[0], "cr101-4d-four-player-restart")

    def test_cia_w6_cr101_4d_rejects_unknown_after_dependency(self):
        # Negative: malformed obligation referencing a nonexistent prior choice fails closed.
        rows = [
            {"id": "a1", "seat": "A"},
            {"id": "a2", "seat": "A", "after": "missing"},
        ]
        with self.assertRaises(GameRuleError):
            self._issue("A", discard_obligations=rows)


class RulesCiaW6CardsAndOwnershipTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_cia_w6_cr108_3b_outside_owner_precedence_and_fail_closed(self):
        # Positive: involved game (CR 108.3) > sideboard starter (CR 100.4) > legal owner.
        involved = CardInstance("o1", "O1", "oracle-1", "Sample", "A", "B", "exile")
        self.assertEqual(
            "A",
            CardInstance.outside_owner(involved=involved, sideboard_starter="C", legal_owner="D"),
        )
        self.assertEqual(
            "C",
            CardInstance.outside_owner(sideboard_starter="C", legal_owner="D"),
        )
        self.assertEqual("D", CardInstance.outside_owner(legal_owner="D"))
        # Negative: blank owner, missing owner, and non-card objects fail closed.
        for kwargs in (
            {"sideboard_starter": "", "legal_owner": "D"},
            {"sideboard_starter": "  ", "legal_owner": "D"},
            {},
        ):
            with self.assertRaises(ValueError):
                CardInstance.outside_owner(**kwargs)
        token = CardInstance("t1", "T1", "oracle-t", "Soldier", "A", "A", "battlefield", object_kind="token")
        with self.assertRaises(ValueError):
            CardInstance.outside_owner(involved=token, sideboard_starter="C", legal_owner="D")
        # Interaction: DeckLoader.prepare_match / reserve_owner binds sideboard starter over legal owner.
        spell_name = "Plains"
        mini_db = SimpleNamespace(
            cards={spell_name: SimpleNamespace(name=spell_name, type_line="Basic Land — Plains", faces=(), layout="normal")},
            lookup=lambda name, fuzzy=False: mini_db.cards[name],
        )
        pool = MatchPool("limited", (spell_name,) * 41, product_counts=(3, 3))
        match = DeckLoader(mini_db).prepare_match(dict.fromkeys((("A",), ("B",)), (pool, (range(40),))))
        self.assertEqual("A", match.reserve_owner("A", 40, legal_owner="B"))
        with self.assertRaises(ValueError):
            match.reserve_owner("A", 0, legal_owner="B")

    def test_cia_w6_cr108_5_nontraditional_start_and_outside_entry_guard(self):
        # Positive: traditional cards (including Conspiracy per CR 108.2a/315) and dungeons are allowed
        # by CR 108.5's outside-entry guard; all other nontraditional card types are rejected.
        for type_line, layout, expected in (
            ("Creature — Elf", "normal", True),
            ("Dungeon", "dungeon", True),
            ("Conspiracy", "normal", True),
            ("Plane — Ravnica", "planar", False),
            ("Phenomenon", "planar", False),
            ("Scheme", "normal", False),
            ("Vanguard", "vanguard", False),
            ("Artifact — Attraction", "attraction", False),
            ("Artifact — Contraption", "normal", False),
        ):
            record = SimpleNamespace(type_line=type_line, layout=layout, faces=())
            self.assertEqual(expected, outside_entry_allowed(record), type_line)
        # Negative: nontraditional cards (and Conspiracy outside draft reserve) cannot occupy deck slots.
        plane_record = SimpleNamespace(name="Plane of Testing", type_line="Plane — Test", layout="planar", faces=())
        self.assertIn("nontraditional card", _construction_issue(plane_record))
        conspiracy_record = SimpleNamespace(name="Test Conspiracy", type_line="Conspiracy", layout="normal", faces=())
        self.assertIn("conspiracy", _construction_issue(conspiracy_record))
        traditional_record = SimpleNamespace(name="Grizzly Bears", type_line="Creature — Bear", layout="normal", faces=())
        self.assertIn("nontraditional cards", _construction_issue(traditional_record, supplemental=True))
        # Interaction: live _validate_outside_entry blocks unauthorized and nontraditional entry.
        session = make_session(self.db, self.mishra, self.zimone, players=4, seed=10851)
        plane = CardInstance("ext-plane", "EP1", "oracle-plane", "Test Plane", "A", "A", "outside")
        session.state.cards[plane.object_id] = plane
        fake_db = SimpleNamespace(
            by_oracle_id=lambda oid: SimpleNamespace(type_line="Plane — Test", layout="planar", faces=())
        )
        host = SimpleNamespace(card_db=fake_db, state=session.state)
        with patch("quorune.rules.activated_companion_action.paid_companion_entry", return_value=True):
            with self.assertRaisesRegex(GameRuleError, "cannot enter from outside"):
                _validate_outside_entry(host, plane, "hand")
        with patch("quorune.rules.activated_companion_action.paid_companion_entry", return_value=False):
            with self.assertRaisesRegex(GameRuleError, "authorized action"):
                _validate_outside_entry(host, plane, "hand")


class RulesCiaW6ManaControllerTests(unittest.TestCase):
    def test_cia_w6_cr109_4a_mana_ability_controller_matches_stack_rules(self):
        # Positive + Interaction: Wild Growth controlled by B enchanting A's Island logs
        # B as the triggered mana ability controller while A receives the {G} mana.
        import test_fixed_mana_abilities as mana_mod
        from test_assurance260_02 import ActivationBoundaries

        helper = ActivationBoundaries()
        f = helper.fixture(mana_mod.FixedTriggeredManaRuntimeTests)
        s = f.session(109410)
        island = f.add(s.engine, "Island")
        aura = f.add(s.engine, "Wild Growth", seat="B")
        f.attach(s, aura, island)
        f.ready(s, island)
        f.checkpoint(s)
        f.activate(s, island, mana_output={"U": 1})
        triggered = [e for e in s.state.events if e.code == "mana.triggered"]
        self.assertEqual(1, len(triggered))
        self.assertEqual("B", triggered[0].actor)
        self.assertEqual("A", triggered[0].details.get("recipient"))
        self.assertEqual((1, 1), (s.state.players["A"].mana_pool["U"], s.state.players["A"].mana_pool["G"]))
        self.assertEqual(0, s.state.players["B"].mana_pool["G"])
        # Negative: triggered mana ability does not enter the stack.
        self.assertFalse(s.state.stack)
        f.replay(s, load=True)


class RulesCiaW6CommandZoneAbilitiesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_cia_w6_cr113_6p_all_five_command_objects_function_in_command_zone(self):
        # 1. Emblem functions in the command zone owned and controlled by its creator.
        s = make_session(self.db, self.mishra, self.zimone, players=4, seed=113601)
        prepared = prepare_emblem_creation(
            s.engine,
            "C",
            abilities=("Creatures you control get +1/+1.",),
            display_label="Test Emblem",
        )
        emblem_ref = commit_emblem_creation(s.engine, prepared)
        emblem = next(c for c in s.state.cards.values() if c.ref == emblem_ref)
        self.assertEqual("command", emblem.zone)
        self.assertEqual("C", CardInstance.controller_in_zone(emblem, "command"))
        # Negative: non-command zones cannot treat an emblem as command-zone-controlled.
        self.assertIsNone(CardInstance.controller_in_zone(emblem, "graveyard"))

        # 2. Vanguard avatar functions in the command zone (hand-size modifier + activated ability).
        seats = tuple(
            Seat(
                seat,
                (Card("v" + seat, "Avatar " + seat, Kind.VANGUARD, True, life_modifier=2, hand_modifier=1),),
                (),
            )
            for seat in "AB"
        )
        plan = VariantSetup.resolve(Profile.VANGUARD, seats, 113602)
        bindings = tuple(Avatar("v" + seat, "oracle-" + seat, 1, False, True) for seat in "AB")
        state = GameState(
            "w6-vanguard",
            GameConfig(format_name="vanguard", seed=113602, auto_pass_empty_priority=False),
            {seat: PlayerState(seat, seat) for seat in "AB"},
            {},
            {seat: seat for seat in "AB"},
            {seat: [] for seat in "AB"},
            list(plan.turn_order),
            None,
            None,
        )
        for seat in "AB":
            for n in range(15):
                uid = f"{seat}-{n}"
                state.cards[uid] = CardInstance(uid, uid, "ordinary", f"Card {uid}", seat, seat, "library")
                state.players[seat].zones["library"].append(uid)
        empty_db = SimpleNamespace(by_oracle_id=lambda oid: None)
        vtable = VanguardTable.open_table(plan, bindings, type(s.engine)(empty_db, state))
        avatar = vtable.avatars_in_timestamp_order()[0]
        self.assertEqual("command", avatar.zone)
        # Base 7 + avatar hand_modifier (1) + static command-zone extra_maximum ability (1) = 9.
        self.assertEqual(9, effective_maximum_hand_size(vtable.host, avatar.owner))

        # 3-5. Scheme, Conspiracy, and Plane controller authority resolve cleanly in command zone.
        schemes = tuple(Card(f"sch-{i}", f"Test Scheme {i}", Kind.SCHEME, True) for i in range(20))
        scheme_seats = (Seat("A", schemes), Seat("B"))
        scheme_plan = VariantSetup.resolve(Profile.ARCHENEMY, scheme_seats, 113603, archenemy="A")
        self.assertEqual("A", variant_controller(scheme_plan, "sch-0", expected_owner="A"))

        conspiracy_seats = (
            Seat("A", sideboard=(Card("con1", "Test Conspiracy", Kind.CONSPIRACY, False),), selected=("con1",)),
            Seat("B"),
            Seat("C"),
        )
        conspiracy_plan = VariantSetup.resolve(Profile.CONSPIRACY_DRAFT, conspiracy_seats, 113604)
        self.assertEqual("A", variant_controller(conspiracy_plan, "con1", expected_owner="A"))

        from quorune.rules.planes import CommandCard, PlanarController, PlanarRef, PlanarState, Position

        die = ("planeswalker", "chaos", "blank", "blank", "blank", "blank")
        planes_a = tuple(Card(f"pa-{i}", f"Plane A {i}", Kind.PLANE, True) for i in range(10))
        planes_b = tuple(Card(f"pb-{i}", f"Plane B {i}", Kind.PLANE, True) for i in range(10))
        planar_plan = VariantSetup.resolve(Profile.PLANECHASE, (Seat("A", planes_a), Seat("B", planes_b)), 113605, die=die)
        first_uid = planar_plan.command[0].deck[0].uid
        planar_state = PlanarState(
            PlanarController(tuple(planar_plan.turn_order), planar_plan.turn_order[0]),
            (CommandCard(PlanarRef(first_uid), planar_plan.command[0].owner, False, Position.FACE_UP),),
        )
        self.assertEqual(
            planar_state.control.seat,
            variant_controller(planar_plan, first_uid, planes=planar_state),
        )
        # Negative: wrong owner or missing planar state fails closed.
        with self.assertRaises(Exception):
            variant_controller(scheme_plan, "sch-0", expected_owner="B")
        with self.assertRaises(Exception):
            variant_controller(planar_plan, first_uid, planes=None)


class RulesCiaW6CirclingVulturesTests(unittest.TestCase):
    def test_cia_w6_cr116_2e_circling_vultures_discard_requires_priority_and_hand(self):
        import test_granted_special_actions as grants

        f = grants.GrantedSpecialTests()
        f.setUp()
        f.card.owner = f.card.controller = "A"
        f.card.zone = "hand"
        f.card.printed_name = "Circling Vultures"
        f.state.players["A"].zones["hand"].append(f.card.object_id)
        f.host.card_record = lambda card: SimpleNamespace(
            oracle_id="oracle",
            name="Circling Vultures",
            oracle_text="You may discard Circling Vultures any time you could cast an instant.",
        )
        f.grant = GrantedSpecial(
            kind=GrantedKind.DISCARD,
            actor="A",
            object_id=f.card.object_id,
            incarnation=f.card.logical_object_id,
            authority="oracle",
            turn=f.state.turn_sequence,
        )
        # Positive: offered when A has priority and Circling Vultures is in A's hand.
        actions = _granted_actions(f.host, "A")
        self.assertEqual(1, len(actions))
        key, (_, offer) = next(iter(actions.items()))
        self.assertEqual("Discard Circling Vultures", offer.label)
        # Negative: non-priority seat B cannot discover or execute the special action.
        self.assertEqual({}, _granted_actions(f.host, "B"))
        with self.assertRaises(GameRuleError):
            commit_granted_special(f.host, seat="B", response=f.response())
        # Interaction: committing as A dispatches a DISCARD zone transition without touching the stack.
        payload = offer.to_dict()
        del payload["id"], payload["action"]
        with patch("quorune.zone_transitions.ZoneTransitionOwner.move_card") as move:
            commit_granted_special(f.host, seat="A", response=payload)
            self.assertEqual((f.card.object_id, "graveyard"), move.call_args.args)
            self.assertIs(ZoneTransitionKind.DISCARD, move.call_args.kwargs["transition_kind"])
            self.assertTrue(move.call_args.kwargs["semantic_events"])
        f.host.turn_priority.complete_special_action.assert_called_once_with("A")
        # Negative: once moved out of hand, no longer offered.
        f.card.zone = "graveyard"
        f.state.players["A"].zones["hand"].clear()
        self.assertEqual({}, _granted_actions(f.host, "A"))


class RulesCiaW6SacrificeCountersTests(unittest.TestCase):
    def test_cia_w6_cr122_9_sacrifice_cost_copies_counters_from_snapshot_and_replays(self):
        from tests.test_zack_fair_c10 import ZackFairC10Tests

        class Fixture(ZackFairC10Tests):
            pass

        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        f = Fixture()
        game = f.session(122901)
        source = f.add(game.engine, "Zack Fair")
        target = f.add(game.engine, "Generic Bound Body")
        source.counters.update({"+1/+1": 2, "shield": 1, "lore": 3})
        f.assert_closed(game, source)
        f.prepare(game, mana={"C": 1})
        f.checkpoint(game)
        f.priority(game, "A")
        ability, = [a for a in game.engine._activated_abilities(source) if a.sacrifice_source]
        old_incarnation = source.logical_object_id
        cmd = {"action_id": f"activate:{source.ref}:{ability.ability_id}", "targets": [target.ref], "pay": "auto"}
        # Negative: opponent cannot activate A's sacrifice ability.
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", cmd).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        # Positive: paying sacrifice moves Zack Fair to graveyard with a new incarnation (counters gone).
        self.assertTrue(game.act("pilot:A", cmd).ok)
        dead = game.state.cards[source.object_id]
        self.assertEqual("graveyard", dead.zone)
        self.assertNotEqual(old_incarnation, dead.logical_object_id)
        self.assertFalse(dead.counters)
        game = f.replay(game, load=True)
        # Interaction + Replay: resolution places the same counts of each kind from snapshot onto target.
        f.resolve(game)
        self.assertEqual(
            {"+1/+1": 2, "shield": 1, "lore": 3},
            dict(game.state.cards[target.object_id].counters),
        )
        f.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
