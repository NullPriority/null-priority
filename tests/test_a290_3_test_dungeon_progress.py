from dataclasses import replace
import json
import unittest
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.dungeon_catalog import DUNGEON_CATALOG, DungeonId, VentureMode
from quorune.dungeon_progress import DungeonJourney, DungeonRoomRef, DungeonVisit, VentureOffer, accept_venture, complete_finished_dungeon, prepare_venture


class DungeonProgressTests(unittest.TestCase):
    def test_cr309_inherent_venture_rechecks_entry_mode_at_commit(self):
        from types import SimpleNamespace

        from quorune.dungeon_progress import VentureProgressIntent
        from quorune.dungeon_runtime import commit_venture_progress
        from quorune.errors import GameRuleError
        from quorune.initiative_model import INHERENT_INITIATIVE_VENTURE, INITIATIVE_TRIGGER_PLAYER

        journey = DungeonJourney()
        offer, _ = prepare_venture("B", journey, VentureMode.ORDINARY)
        intent = VentureProgressIntent("S1", journey, offer, offer.destinations[0])
        item = SimpleNamespace(ref="S1", controller="A", semantic_key=INHERENT_INITIATIVE_VENTURE,
                               context={"currently_resolving": True, INITIATIVE_TRIGGER_PLAYER: "B"})
        player = SimpleNamespace(dungeon_journey=journey)
        state = SimpleNamespace(stack=[item], players={"B": player})
        host = SimpleNamespace(active_seats=("A", "B"), state=state)
        with self.assertRaisesRegex(GameRuleError, "No matching resolving venture instruction"):
            commit_venture_progress(host, intent)
        item.context[INITIATIVE_TRIGGER_PLAYER] = "A"
        with self.assertRaisesRegex(GameRuleError, "resolving controller"):
            commit_venture_progress(host, intent)
        self.assertIs(player.dungeon_journey, journey)

    def test_cr309_dungeon_type_stays_outside_playable_deck_inventory(self):
        from types import SimpleNamespace

        from quorune.carddb import CardRecord
        from quorune.commander_pairing import validated_commander_counts
        from quorune.deck import CommanderDeckInventory, DeckDefinition, DeckEntry, DeckLoader

        card = CardRecord(
            oracle_id="test", name="Example", mana_cost="", mana_value=0, type_line="Dungeon — Undercity",
            oracle_text="", power=None, toughness=None, loyalty=None, defense=None, colors=(),
            color_identity=(), keywords=(), produced_mana=(), layout="dungeon", released_at="",
            legalities={"commander": "legal"}, faces=(), raw={},
        )
        creature = replace(card, name="Dungeon Guide", type_line="Creature — Wizard", layout="normal")
        database = SimpleNamespace(lookup={record.name: record for record in (card, creature)}.__getitem__)
        loader = DeckLoader(database)
        for board in ("mainboard", "commander"):
            deck = DeckDefinition("Test", [DeckEntry(card.name, board=board)], [])
            with self.subTest(board=board), self.assertRaisesRegex(ValueError, "nontraditional card"):
                validated_commander_counts(database, None, deck)
            self.assertEqual([f"{card.name} is a nontraditional card and cannot occupy a Commander deck slot"],
                             loader.validate_commander_deck(deck, expected_size=1, require_commander=False,
                                                           check_legality=False))
        deck = DeckDefinition("Test", [DeckEntry(creature.name), DeckEntry(card.name, board="tokens")], [])
        self.assertEqual({creature.name: 1}, CommanderDeckInventory.resolve(database, deck).counts)
        self.assertEqual([], loader.validate_commander_deck(deck, expected_size=1, require_commander=False))
        deck.entries[1].board = "sideboard"
        self.assertIn("Commander decks cannot use a sideboard",
                      loader.validate_commander_deck(deck, expected_size=1, require_commander=False))

    def test_cr309_outside_dungeon_cannot_use_companion_entry(self):
        from types import SimpleNamespace

        from quorune.errors import GameRuleError
        from quorune.rules.activated_companion import ROLE_FIELD
        from quorune.rules.activated_companion_action import paid_companion_entry
        from quorune.zone_transition_model import _validate_outside_entry, filter_prohibited_zone_transitions

        records = {"D": SimpleNamespace(type_line="Dungeon // Card", layout="dungeon", faces=()),
                   "C": SimpleNamespace(type_line="Creature — Cat", layout="normal", faces=())}
        card = SimpleNamespace(zone="outside", object_kind="card", is_card_object=True, is_token=False,
                               oracle_id="D", owner="A", controller="A", object_id="test", ref="C1",
                               logical_object_id="test:1")
        # CR 309.2d: paid companion entry cannot bring a dungeon card into the
        # game from outside, even while outside_entry_allowed keeps allow_dungeon=True.
        role = {"schema_version": 1, "used": True, "object_id": card.object_id, "ref": card.ref,
                "outside_identity": card.logical_object_id, "program_key": "example"}
        player = SimpleNamespace(stats={ROLE_FIELD: role})
        state = SimpleNamespace(cards={"test": card}, players={"A": player})
        host = SimpleNamespace(state=state, card_db=SimpleNamespace(by_oracle_id=records.__getitem__))
        self.assertFalse(paid_companion_entry(host, card, "hand"))
        with self.assertRaisesRegex(GameRuleError, "authorized action"):
            _validate_outside_entry(host, card, "hand")
        with self.assertRaisesRegex(GameRuleError, "authorized action"):
            filter_prohibited_zone_transitions(host, [("test", "hand")], {}, None)
        self.assertEqual("outside", card.zone)
        card.oracle_id = "C"
        self.assertIsNone(_validate_outside_entry(host, card, "hand"))
        role["used"] = False
        with self.assertRaisesRegex(GameRuleError, "authorized action"):
            _validate_outside_entry(host, card, "hand")

    def test_cr309_room_labels_are_not_choice_or_completion_authority(self):
        from unittest.mock import patch

        from quorune.compiler.player_status_conditions import _dungeon_status_condition
        from quorune.semantic_choices.venture import _option

        definition = DUNGEON_CATALOG[DungeonId.UNDERCITY]
        self.assertEqual("Undercity // The Initiative", definition.source_name)
        self.assertEqual("undercity", _dungeon_status_condition("you haven't completed undercity").fact_parameter)
        self.assertIsNone(_dungeon_status_condition("you haven't completed the initiative"))
        self.assertIsNone(_dungeon_status_condition("you haven't completed secret entrance"))
        offer, _ = prepare_venture("A", DungeonJourney(), VentureMode.UNDERCITY)
        room, = offer.destinations
        self.assertEqual({"id": "undercity:0", "label": "Undercity — Secret Entrance"}, _option(room))
        renamed = replace(definition, rooms=(replace(definition.rooms[0], label="Forge"), *definition.rooms[1:]))
        with patch("quorune.semantic_choices.venture.DUNGEON_CATALOG", {DungeonId.UNDERCITY: renamed}):
            self.assertEqual({"id": "undercity:0", "label": "Undercity — Forge"}, _option(room))
        with self.assertRaises(ValueError):
            accept_venture("A", offer.journey, offer, "Secret Entrance")
        entered = accept_venture("A", offer.journey, offer, room)
        self.assertEqual("dungeon-room:undercity:0", entered.active.room.program_key)

    def test_cr309_completion_preflights_all_owners_and_live_room_triggers(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        from quorune import dungeon_runtime as runtime
        from quorune.errors import StateInvariantError

        mine = DungeonId.LOST_MINE
        bottom = DungeonJourney(DungeonVisit(DungeonRoomRef(mine, 6), 2), 1)
        players = {}
        cards = {}
        for seat in ("A", "B"):
            oid = f"{seat}:2"
            players[seat] = SimpleNamespace(dungeon_journey=bottom, in_game=True, zones={"command": [oid]})
            cards[oid] = SimpleNamespace(object_id=oid, printed_name="Lost Mine of Phandelver",
                                         object_kind="dungeon", zone="command", owner=seat, controller=seat)
        state = SimpleNamespace(players=players, cards=cards, stack=[], pending_trigger_batches=[])
        host = SimpleNamespace(state=state, _stable_runtime_id=lambda kind, key: key,
                               apnap_order=lambda: ("B", "A"))
        plan = runtime.prepare_dungeon_completions(host)
        self.assertEqual(("B", "A"), tuple(change.owner for change in plan))
        self.assertTrue(all(change.after == DungeonJourney(None, 2, ((mine, 1),)) for change in plan))

        pending = SimpleNamespace(ref="S1", source_object_id="A:1",
                                  event_facts={"original_dungeon_room_trigger": "S1"})
        state.pending_trigger_batches.append(SimpleNamespace(items=[pending]))
        self.assertEqual(plan, runtime.prepare_dungeon_completions(host))
        pending.source_object_id = "A:2"
        self.assertEqual(plan[:1], runtime.prepare_dungeon_completions(host))
        with patch.object(runtime, "_remove_source", side_effect=AssertionError("partial removal")) as remove:
            with self.assertRaises(StateInvariantError):
                runtime.commit_dungeon_completions(host, plan)
            state.pending_trigger_batches.clear()
            for forged in (plan[:1], plan[::-1], plan + plan,
                           (plan[0], replace(plan[1], after=DungeonJourney()))):
                with self.assertRaises(StateInvariantError):
                    runtime.commit_dungeon_completions(host, forged)
            cards["A:2"].controller = "B"
            with self.assertRaises(StateInvariantError):
                runtime.commit_dungeon_completions(host, plan)
            remove.assert_not_called()
        self.assertEqual([bottom, bottom], [p.dungeon_journey for p in players.values()])
        cards["A:2"].controller = "A"
        self.assertEqual(plan, runtime.prepare_dungeon_completions(host))
        runtime.validate_dungeon_membership(host)

    def test_cr309_source_identity_and_command_membership(self):
        from types import SimpleNamespace

        from quorune.dungeon_runtime import validate_dungeon_membership
        from quorune.errors import StateInvariantError

        visit = DungeonVisit(DungeonRoomRef(DungeonId.LOST_MINE, 0), 1)
        owner = SimpleNamespace(dungeon_journey=DungeonJourney(visit), in_game=True,
                                zones={"command": ["p1:1"]})
        other = SimpleNamespace(dungeon_journey=None, in_game=True, zones={"command": []})
        source = SimpleNamespace(object_id="p1:1", printed_name="Lost Mine of Phandelver",
                                 object_kind="dungeon", zone="command", owner="p1", controller="p1")
        state = SimpleNamespace(players={"p1": owner, "p2": other}, cards={"p1:1": source})
        host = SimpleNamespace(state=state, _stable_runtime_id=lambda kind, key: key)
        validate_dungeon_membership(host)
        for field, bad in (("printed_name", "Undercity"), ("zone", "battlefield"),
                           ("owner", "p2"), ("controller", "p2"), ("object_id", "foreign")):
            original = getattr(source, field)
            setattr(source, field, bad)
            with self.subTest(field=field), self.assertRaises(StateInvariantError):
                validate_dungeon_membership(host)
            setattr(source, field, original)
        owner.zones["command"].append("p1:1")
        with self.assertRaises(StateInvariantError):
            validate_dungeon_membership(host)

    def test_cr309_branch_replay_and_retirement(self):
        mine = DungeonId.LOST_MINE
        empty = DungeonJourney()
        entry, retired = prepare_venture("p1", empty, VentureMode.ORDINARY)
        self.assertIsNone(retired)
        self.assertTrue(all(room.index == 0 for room in entry.destinations))
        start = accept_venture("p1", empty, entry, DungeonRoomRef(mine, 0))
        branch, _ = prepare_venture("p1", start, VentureMode.UNDERCITY)
        self.assertEqual((DungeonRoomRef(mine, 1), DungeonRoomRef(mine, 2)), branch.destinations)
        saved = start.to_dict()
        replay = VentureOffer.from_dict(json.loads(json.dumps(branch.to_dict())))
        for room in branch.destinations:
            entered = accept_venture("p1", start, replay, room)
            self.assertEqual(DungeonVisit(room, 1), entered.active)
            self.assertEqual(entered, accept_venture("p1", start, branch, room))
        for seat, room in (("p2", branch.destinations[0]), ("p1", DungeonRoomRef(mine, 6)),
                           ("p1", DungeonRoomRef(DungeonId.UNDERCITY, 0))):
            with self.assertRaises(ValueError):
                accept_venture(seat, start, replay, room)
        self.assertEqual(saved, start.to_dict())
        self.assertEqual((start, None), complete_finished_dungeon(start, ()))
        bottom = DungeonJourney(DungeonVisit(DungeonRoomRef(mine, 6), 1))
        self.assertEqual((bottom, None), complete_finished_dungeon(bottom, (1,)))
        done, removed = complete_finished_dungeon(bottom, ())
        self.assertEqual(bottom.active, removed)
        self.assertEqual(DungeonJourney(None, 1, ((mine, 1),)), done)
        self.assertEqual((done, None), complete_finished_dungeon(done, ()))
        fresh, retired = prepare_venture("p1", bottom, VentureMode.UNDERCITY)
        self.assertEqual((done, removed), (fresh.journey, retired))
        top = DungeonRoomRef(DungeonId.UNDERCITY, 0)
        self.assertEqual((top,), fresh.destinations)
        self.assertEqual(DungeonVisit(top, 2), accept_venture("p1", done, fresh, top).active)


class DungeonVentureNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "venture.sqlite3"
        names = ("bound-effect-program-cards.json", "dungeon-cards.json", "venture-dungeon-cards.json",
                 "paid-sacrifice-creature-stat-cards.json", "initiative-dungeon-cards.json",
                 "fixed-extra-turn-cards.json", "dungeon-status-cards.json", "venture-followup-cards.json",
                 "dungeon-observer-cards.json")
        build_fixture_database([ROOT / "tests/fixtures" / name for name in names], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Venture witness", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                                        DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _choose(self, session, **response):
        result = session.act("pilot:A", {"action_id": "choose", **response})
        self.assertTrue(result.ok, result.summary)

    def _room_options(self, session):
        self.assertEqual("semantic.choice", session.state.pending_decision.kind)
        return tuple(option["id"] for option in session.packet("pilot:A", full=True)["decision"]["ctx"]["options"])

    def _order_triggers(self, session, count):
        self.assertEqual("trigger.order", session.state.pending_decision.kind)
        packet = session.packet("pilot:A", full=True)["decision"]
        refs = [row["id"] for row in packet["ctx"]["triggers"]]
        self.assertEqual(count, len(refs))
        self.assertEqual(count, len(set(refs)))
        command = {"action_id": "order", "triggers": refs}
        before = session.state.to_dict()
        self.assertFalse(session.act("pilot:B", command).ok)
        self.assertEqual(before, session.state.to_dict())
        result = session.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

    def _activate_map(self, session, card):
        self.priority(session, "A")
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [action for action in actions if action["id"].startswith(f"activate:{card.ref}:")
                   and not action.get("mana_ability")]
        result = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)

    def _reach_last_room(self, seed, *, reenter=False, status_watch=False, room_multiplier=False, completion_watch=False):
        from quorune.card_programs import bind_semantic_program_runtime
        from quorune.dungeon_progress import DUNGEON_VENTURE_CAPABILITY
        from quorune.record import authoritative_state_hash

        session = self.session(seed)
        veteran = self.add(session.engine, "Veteran Dungeoneer", zone="hand")
        maps = tuple(self.add(session.engine, "Dungeon Map", ref=f"venture-map-{index}") for index in range(3))
        mana = {"C": 13, "W": 1, "R": 1}
        if room_multiplier:
            hama = self.add(session.engine, "Hama Pashar, Ruin Seeker", zone="hand", ref="venture-hama")
            other_hama = self.add(session.engine, "Hama Pashar, Ruin Seeker", seat="B", ref="venture-other-hama")
            self.assert_closed(session, hama)
            self.assert_closed(session, other_hama)
            mana.update(C=14, W=2, U=1)
        if completion_watch:
            completion_sources = (
                self.add(session.engine, "Sefris of the Hidden Ways", zone="hand", ref="venture-sefris"),
                self.add(session.engine, "Varis, Silverymoon Ranger", zone="hand", ref="venture-varis"),
            )
            crawler = self.add(session.engine, "Dungeon Crawler", zone="graveyard", ref="venture-crawler")
            self.add(session.engine, "Dungeon Crawler", seat="B", zone="graveyard", ref="venture-other-crawler")
            self.add(session.engine, "Grizzly Bears", zone="graveyard", ref="venture-reanimation")
            for card in (*completion_sources, crawler):
                self.assert_closed(session, card)
            mana.update(C=14, W=2, U=1, B=1, G=2)
        if reenter:
            self.add(session.engine, "Clattering Skeletons", ref="venture-skeletons")
            self.add(session.engine, "Fling", zone="hand", ref="venture-fling")
        if status_watch:
            for card in (self.add(session.engine, "Gloom Stalker", ref="venture-stalker"),
                         self.add(session.engine, "Gloom Stalker", seat="B", ref="venture-other-stalker"),
                         self.add(session.engine, "Nadaar, Selfless Paladin")):
                self.assert_closed(session, card)
        for card in (veteran, maps[0]):
            self.assert_closed(session, card)
        program, = [program for program in session.engine.semantics.programs_for_oracle(veteran.oracle_id)
                    if DUNGEON_VENTURE_CAPABILITY in program.capability_dependencies]
        deps = tuple(cap for cap in program.capability_dependencies if cap != DUNGEON_VENTURE_CAPABILITY)
        forged = replace(program, capability_dependencies=deps,
                         capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(forged, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + DUNGEON_VENTURE_CAPABILITY, binding["blockers"])
        self.prepare(session, mana=mana)
        self.checkpoint(session)
        self.cast_for(session, "A", veteran)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual(("lost_mine:0", "mad_mage:0", "tomb:0"), self._room_options(session))
        before = authoritative_state_hash(session.state)
        for seat, choice in (("B", "lost_mine:0"), ("A", "undercity:0"), ("A", "lost_mine:6")):
            self.assertFalse(session.act(f"pilot:{seat}", {"action_id": "choose", "choice": choice}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        self._choose(session, choice="lost_mine:0")
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        private = session.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertIsNone(session.packet("pilot:C", full=True)["decision"])
        self._choose(session, cards={"top": private, "bottom": []})
        source, = [card for card in session.state.cards.values() if card.object_kind == "dungeon"]
        self.assertEqual(("A", "command"), (source.owner, source.zone))

        self._activate_map(session, maps[0])
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual(("lost_mine:1", "lost_mine:2"), self._room_options(session))
        self._choose(session, choice="lost_mine:1")
        self.assertIsNone(self.resolve(session))
        self.assertTrue(any(card.printed_name == "Goblin Token" and card.controller == "A"
                            for card in session.state.cards.values()))

        if room_multiplier:
            self.cast_for(session, "A", hama)
            self.assertIsNone(self.resolve(session))
        self._activate_map(session, maps[1])
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual(("lost_mine:3", "lost_mine:4"), self._room_options(session))
        self._choose(session, choice="lost_mine:3")
        if room_multiplier:
            self._order_triggers(session, 2)
        self.assertEqual("semantic.target", session.state.pending_decision.kind)
        room_item = session.state.stack[-1]
        self.assertEqual(("dungeon-room:lost_mine:3", source.object_id), (room_item.semantic_key, room_item.source_object_id))
        self.assertFalse(room_item.targets)
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:B", {"action_id": "choose", "targets": [veteran.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self._choose(session, targets=[veteran.ref])
        if room_multiplier:
            self.assertEqual("semantic.target", session.state.pending_decision.kind)
            self._choose(session, targets=[hama.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual({"+1/+1": 1}, session.state.cards[veteran.object_id].counters)
        if room_multiplier:
            self.assertEqual({"+1/+1": 1}, session.state.cards[hama.object_id].counters)
        if completion_watch:
            for card in completion_sources:
                self.cast_for(session, "A", card)
                self.assertIsNone(self.resolve(session))

        self._activate_map(session, maps[2])
        self.resolve_top(session)
        if room_multiplier:
            self._order_triggers(session, 2)
        final = session.state.stack[-1]
        journey = session.state.players["A"].dungeon_journey
        self.assertEqual(DungeonRoomRef(DungeonId.LOST_MINE, 6), journey.active.room)
        self.assertEqual(0, journey.completed)
        self.assertEqual("dungeon-room:lost_mine:6", final.semantic_key)
        return session, source, final

    def test_cr309_live_source_rejects_generic_moves_and_cast_without_mutation(self):
        from quorune.dungeon_runtime import prepare_dungeon_completions
        from quorune.errors import GameRuleError
        from quorune.record import authoritative_state_hash
        from quorune.rules.casting.model import CastProposalError, CastProposalRequest
        from quorune.rules.casting.proposal import _resolve_cast_source
        from quorune.zone_transitions import ZoneTransitionOwner

        session, source, final = self._reach_last_room(309021)
        self.assertEqual((source.owner, source.object_id), (final.controller, final.source_object_id))
        before = authoritative_state_hash(session.state)
        self.assertEqual((), prepare_dungeon_completions(session.engine))
        for destination in ("hand", "battlefield", "graveyard", "exile", "library", "outside"):
            with self.subTest(destination=destination), self.assertRaisesRegex(GameRuleError, "dungeon"):
                ZoneTransitionOwner(session.engine).move_card(source.object_id, destination)
            self.assertEqual(before, authoritative_state_hash(session.state))
        other = session.state.players["B"].zones["library"][-1]
        with self.assertRaisesRegex(GameRuleError, "dungeon"):
            session.engine._move_cards_simultaneously(
                [(other, "graveyard"), (source.object_id, "exile")], reason="generic move",
            )
        self.assertEqual(before, authoritative_state_hash(session.state))
        request = CastProposalRequest(actor=source.owner, card_ref=source.ref, zones=("command",))
        with self.assertRaises(CastProposalError) as rejected:
            _resolve_cast_source(session.engine, request)
        self.assertEqual("not_commander", rejected.exception.reason)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        self.assertEqual((), prepare_dungeon_completions(session.engine))
        self.assertIsNone(self.resolve(session))
        self.assertNotIn(source.object_id, session.state.cards)
        self.assertEqual(1, session.state.players["A"].dungeon_journey.completed)
        self.replay(session)
