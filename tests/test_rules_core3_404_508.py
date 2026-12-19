from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from common import find_fixture_card, keep_all, load_assets, make_session
from quorune.attack_transition_model import (
    AttackRecipient,
    AttackRecipientKind,
    AttackTransitionAssignment,
    AttackTransitionEvent,
    AttackTransitionParticipant,
    _transition_id,
    _transition_payload,
)
from quorune.model import CombatState
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.attack_declaration_mana import (
    CAPABILITY as PLAYER_ATTACK_MANA_CAPABILITY,
    EVENT as PLAYER_ATTACK_EVENT,
    dispatch_player_attack_declaration,
    program_dependencies as player_attack_program_dependencies,
)
from quorune.rules.attack_declaration_thresholds import (
    CAPABILITY as PLAYER_ATTACK_THRESHOLD_CAPABILITY,
)
from quorune.rules.attacking_card_entry import (
    AttackingEntryRecipient,
    commit_attacking_entry,
)
from quorune.rules.graveyard_arrival_order import GraveyardArrivalChoiceRequired
from quorune.semantics import SemanticProgram


class Core3Rules404And508Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls._prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        cls._prepared_rules_by_players.clear()
        cls.db.close()

    def make_session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
            prepared_rules_by_players=self._prepared_rules_by_players,
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine.state.priority_player = None
        session.engine.state.priority_passes = []
        session.engine.state.active_player = "A"
        session.engine.state.phase = "precombat_main"
        session.engine.state.step = "main"
        return session

    @staticmethod
    def card(engine, owner: str, name: str):
        return find_fixture_card(engine, owner, name)

    # ------------------------------------------------------------------
    # CR 404.3 — Simultaneous graveyard arrival ordering
    # ------------------------------------------------------------------
    def test_404_3_same_owner_simultaneous_order_prompts_commits_both_orders_and_replays(
        self,
    ):
        for offset, reverse in enumerate((False, True)):
            with self.subTest(reverse=reverse):
                session = self.make_session(404301 + offset)
                engine = session.engine
                first = self.card(engine, "A", "Sol Ring")
                second = self.card(engine, "A", "Sensei's Divining Top")
                origin_first = first.zone
                origin_second = second.zone

                result = engine._move_cards_simultaneously(
                    [
                        (first.object_id, "graveyard"),
                        (second.object_id, "graveyard"),
                    ],
                    reason="CR 404.3 same-owner simultaneous witness",
                    log=False,
                    prompt_graveyard_order=True,
                )
                self.assertEqual([], result)
                self.assertEqual(origin_first, first.zone)
                self.assertEqual(origin_second, second.zone)

                decision = engine.state.pending_decision
                self.assertIsNotNone(decision)
                self.assertEqual("graveyard.order", decision.kind)
                self.assertEqual(["A"], decision.actors)
                self.assertEqual(["order"], decision.allowed_actions)

                projector = StateProjector(self.db, engine.state)
                proj_a = projector._decision("pilot:A")
                proj_b = projector._decision("pilot:B")
                self.assertIsNotNone(proj_a)
                self.assertIsNone(proj_b)
                self.assertEqual("bottom_to_top", proj_a["ctx"]["order"])
                self.assertEqual(
                    {first.ref, second.ref},
                    {row["id"] for row in proj_a["ctx"]["objects"]},
                )

                # Snapshot checkpoint right at the pending prompt for exact replay verification.
                session.initial_checkpoint = checkpoint_envelope(engine.state)
                session.commands.clear()
                session.decisions.clear()

                chosen_cards = [second, first] if reverse else [first, second]
                res = session.act(
                    "pilot:A",
                    {"action_id": "order", "cards": [c.ref for c in chosen_cards]},
                )
                self.assertTrue(res.ok, res.summary)
                self.assertIsNotNone(engine.state.pending_decision)
                self.assertEqual("priority", engine.state.pending_decision.kind)
                self.assertEqual(["A"], engine.state.pending_decision.actors)
                self.assertEqual(
                    [c.object_id for c in chosen_cards],
                    engine.state.players["A"].zones["graveyard"],
                )
                self.assertEqual(first.zone_timestamp, second.zone_timestamp)

                with tempfile.TemporaryDirectory() as tmp:
                    record_dir = Path(tmp) / f"cr4043-order-{int(reverse)}"
                    session.save(record_dir)
                    replay = replay_record(record_dir, self.db, verify=True)
                self.assertTrue(replay["ok"], replay)
                self.assertEqual(1, replay["commands"])

    def test_404_3_multi_owner_apnap_private_order_collection_and_replay(self):
        session = self.make_session(404305, players=4)
        engine = session.engine
        # Active player B => APNAP order is B, C, D, A => C chooses before A.
        engine.state.active_player = "B"
        c1 = self.card(engine, "C", "Sol Ring")
        c2 = self.card(engine, "C", "Sensei's Divining Top")
        a1 = self.card(engine, "A", "Sol Ring")
        a2 = self.card(engine, "A", "Sensei's Divining Top")
        d1 = self.card(engine, "D", "Sol Ring")

        engine._move_cards_simultaneously(
            [
                (a1.object_id, "graveyard"),
                (c1.object_id, "graveyard"),
                (d1.object_id, "graveyard"),
                (a2.object_id, "graveyard"),
                (c2.object_id, "graveyard"),
            ],
            reason="CR 404.3 multi-owner APNAP witness",
            log=False,
            prompt_graveyard_order=True,
        )

        decision1 = engine.state.pending_decision
        self.assertIsNotNone(decision1)
        self.assertEqual("graveyard.order", decision1.kind)
        self.assertEqual(["C"], decision1.actors)
        projector = StateProjector(self.db, engine.state)
        self.assertIsNotNone(projector._decision("pilot:C"))
        for other in ("A", "B", "D"):
            self.assertIsNone(projector._decision(f"pilot:{other}"))

        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        # C submits [c2, c1] (bottom to top).
        res_c = session.act("pilot:C", {"action_id": "order", "cards": [c2.ref, c1.ref]})
        self.assertTrue(res_c.ok, res_c.summary)

        # Next owner in APNAP order is A; C's choice must not leak into A's prompt payload.
        decision2 = engine.state.pending_decision
        self.assertIsNotNone(decision2)
        self.assertEqual("graveyard.order", decision2.kind)
        self.assertEqual(["A"], decision2.actors)
        projector = StateProjector(self.db, engine.state)
        proj_a = projector._decision("pilot:A")
        self.assertIsNotNone(proj_a)
        for other in ("B", "C", "D"):
            self.assertIsNone(projector._decision(f"pilot:{other}"))
        proj_a_json = json.dumps(proj_a)
        self.assertNotIn(c1.ref, proj_a_json)
        self.assertNotIn(c2.ref, proj_a_json)
        # No card has moved until every owner finishes ordering.
        self.assertEqual([], engine.state.players["C"].zones["graveyard"])
        self.assertEqual([], engine.state.players["A"].zones["graveyard"])
        self.assertEqual([], engine.state.players["D"].zones["graveyard"])

        # A submits [a2, a1] (bottom to top).
        res_a = session.act("pilot:A", {"action_id": "order", "cards": [a2.ref, a1.ref]})
        self.assertTrue(res_a.ok, res_a.summary)
        self.assertIsNotNone(engine.state.pending_decision)
        self.assertEqual("priority", engine.state.pending_decision.kind)
        self.assertEqual(["B"], engine.state.pending_decision.actors)
        self.assertEqual(
            [c2.object_id, c1.object_id],
            engine.state.players["C"].zones["graveyard"],
        )
        self.assertEqual(
            [a2.object_id, a1.object_id],
            engine.state.players["A"].zones["graveyard"],
        )
        self.assertEqual([d1.object_id], engine.state.players["D"].zones["graveyard"])
        timestamps = {card.zone_timestamp for card in (c1, c2, a1, a2, d1)}
        self.assertEqual(1, len(timestamps))

        with tempfile.TemporaryDirectory() as tmp:
            record_dir = Path(tmp) / "cr4043-apnap"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(2, replay["commands"])

    def test_404_3_single_card_token_and_replacement_redirect_skip_prompt(self):
        # Single card
        session = self.make_session(404310)
        engine = session.engine
        solo = self.card(engine, "A", "Sol Ring")
        engine._move_cards_simultaneously(
            [(solo.object_id, "graveyard")],
            reason="single card witness",
            prompt_graveyard_order=True,
        )
        self.assertIsNone(engine.state.pending_decision)
        self.assertEqual([solo.object_id], engine.state.players["A"].zones["graveyard"])

        # Card + token (only 1 physical card enters graveyard)
        other = self.card(engine, "A", "Sensei's Divining Top")
        token_ref = engine.create_token(
            "A", name="Order Skip Token", characteristics={"type_line": "Token Creature"}
        )[0]
        token = next(c for c in engine.state.cards.values() if c.ref == token_ref)
        engine._move_cards_simultaneously(
            [(other.object_id, "graveyard"), (token.object_id, "graveyard")],
            reason="token plus card witness",
            prompt_graveyard_order=True,
        )
        self.assertIsNone(engine.state.pending_decision)
        self.assertIn(other.object_id, engine.state.players["A"].zones["graveyard"])
        self.assertIn(token.object_id, engine.state.players["A"].zones["graveyard"])

        # Replacement redirect (Dauthi Voidwalker sends A's cards to exile -> no graveyard prompt)
        session2 = self.make_session(404311)
        eng2 = session2.engine
        voidwalker = self.card(eng2, "B", "Dauthi Voidwalker")
        eng2.move_card(voidwalker.object_id, "battlefield", controller="B", log=False)
        v1 = self.card(eng2, "A", "Sol Ring")
        v2 = self.card(eng2, "A", "Sensei's Divining Top")
        eng2._move_cards_simultaneously(
            [(v1.object_id, "graveyard"), (v2.object_id, "graveyard")],
            reason="replacement redirect witness",
            prompt_graveyard_order=True,
        )
        self.assertIsNone(eng2.state.pending_decision)
        self.assertEqual("exile", v1.zone)
        self.assertEqual("exile", v2.zone)

    def test_404_3_rejects_wrong_actor_duplicate_missing_and_extra_refs_atomically(self):
        session = self.make_session(404315)
        engine = session.engine
        first = self.card(engine, "A", "Sol Ring")
        second = self.card(engine, "A", "Sensei's Divining Top")
        engine._move_cards_simultaneously(
            [(first.object_id, "graveyard"), (second.object_id, "graveyard")],
            reason="CR 404.3 validation witness",
            prompt_graveyard_order=True,
        )
        before_hash = authoritative_state_hash(engine.state)

        for principal, payload in (
            ("pilot:B", {"action_id": "order", "cards": [first.ref, second.ref]}),
            ("pilot:A", {"action_id": "order", "cards": [first.ref, first.ref]}),
            ("pilot:A", {"action_id": "order", "cards": [first.ref]}),
            ("pilot:A", {"action_id": "order", "cards": [first.ref, second.ref, "C:fake"]}),
            ("pilot:A", {"action_id": "pass"}),
        ):
            with self.subTest(principal=principal, payload=payload):
                res = session.act(principal, payload)
                self.assertFalse(res.ok)
                self.assertEqual(before_hash, authoritative_state_hash(engine.state))
                self.assertIsNotNone(engine.state.pending_decision)
                self.assertEqual("graveyard.order", engine.state.pending_decision.kind)

        ok = session.act("pilot:A", {"action_id": "order", "cards": [second.ref, first.ref]})
        self.assertTrue(ok.ok, ok.summary)
        self.assertEqual(
            [second.object_id, first.object_id],
            engine.state.players["A"].zones["graveyard"],
        )

    def test_404_3_legacy_default_keeps_caller_order_and_require_flag_raises(self):
        session = self.make_session(404320)
        engine = session.engine
        first = self.card(engine, "A", "Sol Ring")
        second = self.card(engine, "A", "Sensei's Divining Top")
        with self.assertRaises(GraveyardArrivalChoiceRequired):
            engine._move_cards_simultaneously(
                [(first.object_id, "graveyard"), (second.object_id, "graveyard")],
                reason="require flag witness",
                require_graveyard_order=True,
            )
        # No mutation occurred before exception.
        self.assertEqual([], engine.state.players["A"].zones["graveyard"])
        self.assertIsNone(engine.state.pending_decision)

        # Default compatibility path commits synchronously in caller order.
        engine._move_cards_simultaneously(
            [(second.object_id, "graveyard"), (first.object_id, "graveyard")],
            reason="legacy default witness",
        )
        self.assertEqual(
            [second.object_id, first.object_id],
            engine.state.players["A"].zones["graveyard"],
        )
        self.assertIsNone(engine.state.pending_decision)

    # ------------------------------------------------------------------
    # CR 508.3c — Generalized player.attacks declaration trigger dispatch
    # ------------------------------------------------------------------
    @staticmethod
    def _mock_host(programs):
        recorded = []

        def dispatch(event, context, *, sources, trigger_batch):
            recorded.append((event, copy.deepcopy(dict(context)), sources))
            trigger_batch.append(SimpleNamespace(event=event, context=context))
            return [f"S-{len(recorded)}"]

        return SimpleNamespace(
            semantics=SimpleNamespace(
                programs_for_event=lambda name: programs if name == PLAYER_ATTACK_EVENT else ()
            ),
            _dispatch_semantic_event=dispatch,
            recorded=recorded,
        )

    @staticmethod
    def _attack_event(assignments, participants, *, active="A"):
        payload = _transition_payload(
            turn_sequence=1,
            priority_epoch=1,
            active_player=active,
            shared_combat=None,
            participants=tuple(participants),
            assignments=tuple(assignments),
        )
        return AttackTransitionEvent(
            transition_id=_transition_id(payload),
            turn_sequence=1,
            priority_epoch=1,
            active_player=active,
            assignments=tuple(assignments),
            participants=tuple(participants),
        )

    def test_508_3c_general_player_attacks_with_creature_fires_once_with_sealed_facts(self):
        program = SimpleNamespace(
            event=PLAYER_ATTACK_EVENT,
            active_zone="battlefield",
            capability_dependencies=("trigger.event.player_attacks_with",),
        )
        host = self._mock_host((program,))
        p1 = AttackTransitionParticipant(
            "x1", "x1@1", "C:x1", "A", True, keywords=("flying",)
        )
        p2 = AttackTransitionParticipant(
            "x2", "x2@1", "C:x2", "A", True, keywords=("trample",)
        )
        event = self._attack_event(
            (
                AttackTransitionAssignment("x1", AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")),
                AttackTransitionAssignment("x2", AttackRecipient(AttackRecipientKind.PLAYER, "C", "C")),
            ),
            (p1, p2),
        )
        batch = []
        refs = dispatch_player_attack_declaration(host, event, receivers=(), trigger_batch=batch)
        self.assertEqual(["S-1"], refs)
        self.assertEqual(1, len(host.recorded))
        ev_name, ctx, _ = host.recorded[0]
        self.assertEqual(PLAYER_ATTACK_EVENT, ev_name)
        self.assertEqual("A", ctx["player"])
        self.assertEqual(2, ctx["attacker_count"])
        self.assertEqual(["C:x1", "C:x2"], ctx["attacker_refs"])
        self.assertEqual(["creature"], ctx["attack_types"])
        self.assertEqual(["flying", "trample"], ctx["attack_keywords"])
        self.assertEqual(["B", "C"], ctx["defending_players"])
        self.assertEqual(["player"], ctx["recipient_kinds"])

    def test_508_3c_negative_empty_noncreature_and_other_controller_do_not_fire(self):
        program = SimpleNamespace(
            event=PLAYER_ATTACK_EVENT,
            active_zone="battlefield",
            capability_dependencies=("trigger.event.player_attacks_with",),
        )
        host = self._mock_host((program,))
        # Empty declaration
        empty = SimpleNamespace(assignments=(), participants=())
        self.assertEqual((), dispatch_player_attack_declaration(host, empty, receivers=(), trigger_batch=[]))
        # Non-creature participant (synthetic guard test bypassing AttackTransitionEvent's own invariant)
        non_creature_assignments = (
            AttackTransitionAssignment("n1", AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")),
        )
        non_creature_participants = (
            AttackTransitionParticipant("n1", "n1@1", "C:n1", "A", False),
        )
        non_creature = SimpleNamespace(
            transition_id="syn-noncreature",
            active_player="A",
            assignments=non_creature_assignments,
            participants=non_creature_participants,
            to_dict=lambda: {"assignments": [], "participants": []},
        )
        self.assertEqual((), dispatch_player_attack_declaration(host, non_creature, receivers=(), trigger_batch=[]))
        # Participant controlled by another player (not active_player)
        other_ctrl = SimpleNamespace(
            transition_id="syn-other-ctrl",
            active_player="A",
            assignments=(
                AttackTransitionAssignment("o1", AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")),
            ),
            participants=(
                AttackTransitionParticipant("o1", "o1@1", "C:o1", "C", True),
            ),
            to_dict=lambda: {"assignments": [], "participants": []},
        )
        self.assertEqual((), dispatch_player_attack_declaration(host, other_ctrl, receivers=(), trigger_batch=[]))
        self.assertEqual([], host.recorded)

        # Undeclared creature entering attacking via effect never triggers player.attacks
        session = self.make_session(508301)
        engine = session.engine
        attacker = self.card(engine, "A", "Goblin Engineer")
        engine.move_card(attacker.object_id, "battlefield", controller="A", log=False)
        engine.state.combat = CombatState()
        commit_attacking_entry(engine, attacker, AttackingEntryRecipient("B", None))
        self.assertFalse(
            any(
                e.code == "trigger.queue" and e.details.get("event") == PLAYER_ATTACK_EVENT
                for e in engine.state.events
            )
        )

    def test_508_3c_live_declaration_triggers_once_filters_keywords_and_replays(self):
        for offset, keyword, expect_fire in ((0, "flying", True), (1, "vigilance", False)):
            with self.subTest(keyword=keyword, expect_fire=expect_fire):
                session = self.make_session(508310 + offset)
                engine = session.engine
                observer = self.card(engine, "A", "Island")
                engine.move_card(observer.object_id, "battlefield", controller="A", log=False)
                # Place a flying creature controlled by A ready to attack.
                flyer_ref = engine.create_token(
                    "A",
                    name="Sky Scout",
                    characteristics={
                        "type_line": "Token Creature — Bird",
                        "power": "2",
                        "toughness": "2",
                        "keywords": ["flying"],
                    },
                )[0]
                flyer = next(c for c in engine.state.cards.values() if c.ref == flyer_ref)
                flyer.acquired_control_turn_count = -1

                program = SemanticProgram(
                    key=f"test:cr508-3c-{keyword}",
                    oracle_id=observer.oracle_id,
                    ability_id=f"test:cr508-3c-{keyword}",
                    label=f"Whenever a player attacks with a {keyword} creature, gain 1 life",
                    event=PLAYER_ATTACK_EVENT,
                    active_zone="battlefield",
                    event_condition={
                        "all": [
                            {"field": "player", "op": "eq", "value": "$source.controller"},
                            {"field": "attack_types", "op": "contains_any", "value": ["creature"]},
                            {"field": "attack_keywords", "op": "contains_any", "value": [keyword]},
                        ]
                    },
                    effects=[{"op": "life", "player": "$controller", "delta": 1}],
                    trust_level="provisional",
                )
                engine.state.config.semantic_policy = "allow_provisional"
                engine.semantics.put(program)
                engine._semantic_trust_cache.clear()
                engine.state.phase = "combat"
                engine.state.step = "declare_attackers"
                engine._issue_attackers()
                session.initial_checkpoint = checkpoint_envelope(engine.state)
                session.commands.clear()
                session.decisions.clear()

                start_life = engine.state.players["A"].life
                res = session.act(
                    "pilot:A",
                    {"action_id": "attack", "attackers": {flyer.ref: "B"}},
                )
                self.assertTrue(res.ok, res.summary)
                matching = [
                    item for item in engine.state.stack if item.semantic_key == program.key
                ]
                self.assertEqual(int(expect_fire), len(matching))
                if expect_fire:
                    self.assertEqual(1, matching[0].context["attacker_count"])
                    self.assertEqual(["B"], matching[0].context["defending_players"])
                    for seat in ("pilot:A", "pilot:B"):
                        p_res = session.act(seat, {"action_id": "pass"})
                        self.assertTrue(p_res.ok, p_res.summary)
                    self.assertEqual(start_life + 1, engine.state.players["A"].life)
                else:
                    self.assertEqual(start_life, engine.state.players["A"].life)

                # Verify replay with the exact same semantics registry.
                with tempfile.TemporaryDirectory() as tmp:
                    sem_path = Path(tmp) / "semantics.json"
                    orig_path = engine.semantics.path
                    try:
                        engine.semantics.path = sem_path
                        engine.semantics.save()
                    finally:
                        engine.semantics.path = orig_path
                    record_dir = Path(tmp) / f"cr5083c-{keyword}"
                    session.save(record_dir)
                    replay = replay_record(
                        record_dir, self.db, verify=True, semantics_path=sem_path
                    )
                self.assertTrue(replay["ok"], replay)

    def test_508_3c_preserves_legacy_mana_and_threshold_capability_guards(self):
        # Legacy mana subscriber receives exact legacy context without extra 508.3c keys.
        mana_program = SimpleNamespace(
            event=PLAYER_ATTACK_EVENT,
            active_zone="battlefield",
            capability_dependencies=(PLAYER_ATTACK_MANA_CAPABILITY,),
        )
        host = self._mock_host((mana_program,))
        p1 = AttackTransitionParticipant("x1", "x1@1", "C:x1", "A", True)
        event = self._attack_event(
            (AttackTransitionAssignment("x1", AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")),),
            (p1,),
        )
        refs = dispatch_player_attack_declaration(host, event, receivers=(), trigger_batch=[])
        self.assertEqual(["S-1"], refs)
        _, ctx, _ = host.recorded[0]
        self.assertEqual({"event_id", "player", "attack_transition"}, set(ctx))

        # Tampered legacy CAPABILITY and THRESHOLD_CAPABILITY programs remain rejected.
        bad_mana = SimpleNamespace(
            event=PLAYER_ATTACK_EVENT,
            active_zone="battlefield",
            capability_dependencies=(PLAYER_ATTACK_MANA_CAPABILITY,),
            target_schema=None,
            cost_schema=None,
            event_condition=None,
            handlers=(),
            trigger_limit=None,
            effects=({"op": "draw", "player": "$controller", "count": 1},),
        )
        with self.assertRaises(ValueError):
            player_attack_program_dependencies(bad_mana)

        bad_threshold = SimpleNamespace(
            event=PLAYER_ATTACK_EVENT,
            active_zone="battlefield",
            capability_dependencies=(PLAYER_ATTACK_THRESHOLD_CAPABILITY,),
            target_schema=None,
            cost_schema=None,
            event_condition={"field": "attacker_count", "op": "gte", "value": 4},
            handlers=(),
            trigger_limit=None,
            coverage=(),
            effects=(),
        )
        with self.assertRaises(ValueError):
            player_attack_program_dependencies(bad_threshold)


if __name__ == "__main__":
    unittest.main()
