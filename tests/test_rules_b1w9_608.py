from __future__ import annotations

import copy
import unittest

from common import find_fixture_card, keep_all, load_assets, make_session
from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.object_predicate import ObjectQuerySpec
from quorune.permissions import PermissionDenied
from quorune.record import authoritative_state_hash
from quorune.selection.apnap import (
    APNAP_RELATIVE_ORDER_OPERATION_ID,
    ActionProcessingDeclaration,
    AffectedActionSubject,
    ApnapClauseSpec,
    MultiClauseApnapPlan,
    MultiObjectProcessingMode,
    declare_action_processing,
    execute_multi_clause_apnap,
    group_affected_subjects_by_apnap,
    pending_relative_order_groups,
    resolve_relative_action_order,
)
from quorune.semantic_choices.engine_coordination import (
    build_untargeted_distribution_choice,
    validate_untargeted_distribution,
)
from quorune.semantic_choices.model import DistributionChoice, SemanticChoiceError
from native_database_fixture import native_database_teardown


class B1w9Cr608Tests(unittest.TestCase):
    """Live & unit conformance tests closing CR 608.2d, 608.2e, and 608.2f."""

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_engine(self, seed: int, *, players: int = 3):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        return session, engine

    def put_creatures_on_battlefield(
        self, engine, owner: str, count: int, *, controller: str | None = None
    ) -> list[CardInstance]:
        found: list[CardInstance] = []
        for card in engine.state.cards.values():
            if (
                card.owner == owner
                and not card.is_commander
                and card.zone != "battlefield"
                and "creature" in str(engine._effective_card_data(card).get("type_line") or "").casefold()
            ):
                engine._remove_from_zone(card)
                engine._reset_zone_change(card, "battlefield")
                card.zone = "battlefield"
                card.controller = controller or owner
                card.known_to = list(engine.seats)
                card.revealed_to = list(engine.seats)
                engine.state.players[card.controller].zones["battlefield"].append(card.object_id)
                found.append(card)
                if len(found) == count:
                    break
        self.assertEqual(count, len(found), f"Could not place {count} creatures for {owner}")
        return found

    def put_spell_on_stack(self, engine, owner: str, name: str, *, ref: str) -> StackItem:
        card = find_fixture_card(engine, owner, name)
        engine._remove_from_zone(card)
        engine._reset_zone_change(card, "stack")
        card.zone = "stack"
        card.controller = owner
        card.known_to = list(engine.seats)
        card.revealed_to = list(engine.seats)
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind="spell",
            controller=owner,
            label=name,
            card_object_id=card.object_id,
            default_destination=(
                "battlefield" if self.db.lookup(name).is_permanent_spell else "graveyard"
            ),
            visibility=list(engine.seats),
            context={"dynamic_effects": [], "currently_resolving": True},
        )
        engine.state.stack.append(item)
        return item

    def cap_for(self, engine, seat: str) -> str:
        pending_id = engine.state.pending_decision.decision_id
        for token, cap in engine.state.capabilities.items():
            if (
                not cap.consumed
                and cap.decision_id == pending_id
                and (cap.actor == seat or cap.principal == f"pilot:{seat}")
            ):
                return token
        raise AssertionError(f"No live capability issued for {seat}")

    # ------------------------------------------------------------------
    # CR 608.2d — generic untargeted division/distribution (minimum 1)
    # ------------------------------------------------------------------
    def test_b1w9_608_2d_untargeted_distribution_validates_minimum_one_and_exact_total(self):
        _, engine = self.make_engine(608901, players=2)
        choice = engine._build_untargeted_distribution_choice(
            "damage_allocation",
            total=4,
            legal_recipients=("c2", "c1", "pB"),
        )
        self.assertIsInstance(choice, DistributionChoice)
        self.assertEqual(1, choice.minimum_each)
        self.assertEqual(4, choice.exact_total)
        self.assertIsNone(choice.maximum_total)
        self.assertEqual(("c1", "c2", "pB"), choice.legal_refs)

        # Subset of recipients is allowed; keys are returned sorted.
        result = engine._validate_untargeted_distribution(
            {"pB": 1, "c1": 3},
            total=4,
            legal_recipients=("c2", "c1", "pB"),
        )
        self.assertEqual({"c1": 3, "pB": 1}, result)
        self.assertEqual(["c1", "pB"], list(result.keys()))

        # All remaining total to a single recipient is also legal.
        single = validate_untargeted_distribution(
            {"c2": 4},
            total=4,
            legal_recipients=("c1", "c2"),
        )
        self.assertEqual({"c2": 4}, single)

    def test_b1w9_608_2d_untargeted_distribution_rejects_zero_illegal_bool_and_wrong_total(self):
        legal = ("c1", "c2", "c3")
        # 0 allocation to a chosen recipient violates CR 608.2d minimum-1.
        with self.assertRaises(SemanticChoiceError):
            validate_untargeted_distribution({"c1": 3, "c2": 0}, total=3, legal_recipients=legal)
        # Negative allocation rejected.
        with self.assertRaises(SemanticChoiceError):
            validate_untargeted_distribution({"c1": 4, "c2": -1}, total=3, legal_recipients=legal)
        # Booleans and floats rejected even though isinstance(True, int) in Python.
        with self.assertRaises(SemanticChoiceError):
            validate_untargeted_distribution({"c1": True, "c2": 2}, total=3, legal_recipients=legal)
        with self.assertRaises(SemanticChoiceError):
            validate_untargeted_distribution({"c1": 1.5, "c2": 1.5}, total=3, legal_recipients=legal)
        # Illegal recipient rejected.
        with self.assertRaises(SemanticChoiceError):
            validate_untargeted_distribution({"c1": 2, "illegal": 1}, total=3, legal_recipients=legal)
        # Wrong exact total rejected.
        with self.assertRaises(SemanticChoiceError):
            validate_untargeted_distribution({"c1": 1, "c2": 1}, total=3, legal_recipients=legal)
        # Empty allocation rejected when exact_total=True and legal recipients exist.
        with self.assertRaises(SemanticChoiceError):
            validate_untargeted_distribution({}, total=3, legal_recipients=legal)
        # minimum_each=0 rejected outright for CR 608.2d untargeted distribution.
        with self.assertRaises(SemanticChoiceError):
            validate_untargeted_distribution({"c1": 3}, total=3, legal_recipients=legal, minimum_each=0)
        # Duplicate legal recipients rejected.
        with self.assertRaises(SemanticChoiceError):
            build_untargeted_distribution_choice("alloc", total=2, legal_recipients=("c1", "c1"))
        # Non-mapping allocation rejected.
        with self.assertRaises(SemanticChoiceError):
            validate_untargeted_distribution(["c1"], total=1, legal_recipients=legal)  # type: ignore[arg-type]

    def test_b1w9_608_2d_untargeted_distribution_partial_caps_and_impossible_empty_recipients(self):
        # Partial ("up to") distribution allows empty or partial positive allocation.
        self.assertEqual(
            {},
            validate_untargeted_distribution(
                {}, total=3, legal_recipients=("c1", "c2"), exact_total=False
            ),
        )
        self.assertEqual(
            {"c1": 2},
            validate_untargeted_distribution(
                {"c1": 2}, total=3, legal_recipients=("c1", "c2"), exact_total=False
            ),
        )
        with self.assertRaises(SemanticChoiceError):
            validate_untargeted_distribution(
                {"c1": 4}, total=3, legal_recipients=("c1", "c2"), exact_total=False
            )

        # Per-recipient caps filter ineligible recipients (cap < minimum_each)
        # and bound max_achievable_total().
        capped_choice = build_untargeted_distribution_choice(
            "counters",
            total=5,
            legal_recipients=("c1", "c2", "c3"),
            minimum_each=2,
            recipient_limits={"c1": 2, "c2": 1, "c3": 2},
        )
        self.assertIsNotNone(capped_choice)
        self.assertEqual(("c1", "c3"), capped_choice.legal_refs)
        self.assertEqual(4, capped_choice.exact_total)
        self.assertEqual(2, capped_choice.maximum_each)
        self.assertEqual(
            {"c1": 2, "c3": 2},
            validate_untargeted_distribution(
                {"c1": 2, "c3": 2},
                total=5,
                legal_recipients=("c1", "c2", "c3"),
                minimum_each=2,
                recipient_limits={"c1": 2, "c2": 1, "c3": 2},
            ),
        )
        with self.assertRaises(SemanticChoiceError):
            validate_untargeted_distribution(
                {"c1": 3, "c3": 1},
                total=5,
                legal_recipients=("c1", "c2", "c3"),
                minimum_each=2,
                recipient_limits={"c1": 2, "c2": 1, "c3": 2},
            )

        # No legal recipients or total < minimum_each: builder returns None,
        # validator accepts only {}.
        self.assertIsNone(build_untargeted_distribution_choice("x", total=3, legal_recipients=()))
        self.assertIsNone(build_untargeted_distribution_choice("x", total=0, legal_recipients=("c1",)))
        self.assertEqual({}, validate_untargeted_distribution({}, total=3, legal_recipients=()))
        with self.assertRaises(SemanticChoiceError):
            validate_untargeted_distribution({"c1": 1}, total=0, legal_recipients=("c1",))

    def test_b1w9_608_2d_untargeted_distribution_seat_scoped_decision_and_replay(self):
        _, engine = self.make_engine(608902, players=2)
        c1, c2 = self.put_creatures_on_battlefield(engine, "B", 2)
        choice = engine._build_untargeted_distribution_choice(
            "damage_allocation", total=3, legal_recipients=(c1.ref, c2.ref)
        )
        self.assertIsNotNone(choice)
        engine.permissions.issue(
            kind="semantic.choice",
            role="pilot",
            actors=["A"],
            allowed_actions=["choose"],
            payload_by_actor={
                "A": {
                    "prompt": "Divide 3 damage among creatures",
                    "choice_schema": choice.choice_schema(),
                }
            },
        )
        before_hash = authoritative_state_hash(engine.state)
        cap_a = self.cap_for(engine, "A")
        # Wrong principal rejected without changing state.
        with self.assertRaises(PermissionDenied):
            engine.permissions.authorize(
                token=cap_a, principal="pilot:B", action="choose", payload={}
            )
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))

        # Re-issue after denied attempt consumes nothing on engine state; verify
        # rejecting a 0-allocation leaves state hash identical, then accept valid split.
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.permissions.issue(
            kind="semantic.choice",
            role="pilot",
            actors=["A"],
            allowed_actions=["choose"],
            payload_by_actor={
                "A": {
                    "prompt": "Divide 3 damage among creatures",
                    "choice_schema": choice.choice_schema(),
                }
            },
        )
        pre_validate_hash = authoritative_state_hash(engine.state)
        with self.assertRaises(SemanticChoiceError):
            engine._validate_untargeted_distribution(
                {c1.ref: 3, c2.ref: 0}, total=3, legal_recipients=(c1.ref, c2.ref)
            )
        self.assertEqual(pre_validate_hash, authoritative_state_hash(engine.state))

        accepted = engine._validate_untargeted_distribution(
            {c1.ref: 2, c2.ref: 1}, total=3, legal_recipients=(c1.ref, c2.ref)
        )
        self.assertEqual(dict(sorted({c1.ref: 2, c2.ref: 1}.items())), accepted)

    # ------------------------------------------------------------------
    # CR 608.2e — multi-sentence APNAP-collect -> apply -> stabilize
    # ------------------------------------------------------------------
    def test_b1w9_608_2e_execute_multi_clause_apnap_collect_apply_stabilize_order(self):
        events: list[str] = []
        board = {"B": ["b1", "b2"], "C": ["c1"], "A": ["a1", "a2"]}
        active_order = ["B", "C", "A"]

        def collect_fn(clause, seat, prior):
            events.append(f"collect:{clause}:{seat}")
            # Later clause sees post-stabilization board only!
            return board[seat][0] if board[seat] else None

        def apply_fn(clause, collected):
            events.append(f"apply:{clause}")
            for seat, pick in collected.items():
                if pick is not None:
                    board[seat].remove(pick)

        def stabilize_fn(clause):
            events.append(f"stabilize:{clause}")
            if clause == "c1":
                # Simulate seat C losing eligibility during stabilization before c2.
                active_order.remove("C")

        trace = execute_multi_clause_apnap(
            ["c1", "c2"],
            apnap_order_fn=lambda: active_order,
            collect_fn=collect_fn,
            apply_simultaneous_fn=apply_fn,
            stabilize_fn=stabilize_fn,
        )
        self.assertEqual(
            [
                "collect:c1:B",
                "collect:c1:C",
                "collect:c1:A",
                "apply:c1",
                "stabilize:c1",
                "collect:c2:B",
                "collect:c2:A",
                "apply:c2",
                "stabilize:c2",
            ],
            events,
        )
        self.assertEqual(["B", "C", "A"], trace[0]["player_order"])
        self.assertEqual({"B": "b1", "C": "c1", "A": "a1"}, trace[0]["choices"])
        self.assertEqual(["B", "A"], trace[1]["player_order"])
        self.assertEqual({"B": "b2", "A": "a2"}, trace[1]["choices"])

        with self.assertRaises(GameRuleError):
            execute_multi_clause_apnap(
                [],
                apnap_order_fn=lambda: ["A"],
                collect_fn=collect_fn,
                apply_simultaneous_fn=apply_fn,
            )

    def test_b1w9_608_2e_live_multi_clause_apnap_second_clause_sees_stabilized_board(self):
        _, engine = self.make_engine(608903, players=3)
        engine.state.active_player = "B"
        self.assertEqual(["B", "C", "A"], engine.apnap_order())

        item = self.put_spell_on_stack(engine, "A", "Chaos Warp", ref="S-b1w9-multi")
        b_creatures = self.put_creatures_on_battlefield(engine, "B", 2)
        c_creatures = self.put_creatures_on_battlefield(engine, "C", 1)
        a_creatures = self.put_creatures_on_battlefield(engine, "A", 2)

        creature_pred = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)).to_dict()
        clause1 = ApnapClauseSpec(
            clause_id="first_sacrifice",
            effect={
                "op": "choose_cards_apnap",
                "actor": "A",
                "players": "all",
                "zone": "battlefield",
                "predicate": creature_pred,
                "count": 1,
                "then": "sacrifice",
                "prompt": "First action: sacrifice a creature",
            },
        )
        clause2 = ApnapClauseSpec(
            clause_id="second_sacrifice",
            effect={
                "op": "choose_cards_apnap",
                "actor": "A",
                "players": "all",
                "zone": "battlefield",
                "predicate": creature_pred,
                "count": 1,
                "then": "sacrifice",
                "prompt": "Second action: sacrifice another creature",
            },
        )

        # Negative plan checks.
        with self.assertRaises(GameRuleError):
            MultiClauseApnapPlan.from_clauses([])
        with self.assertRaises(GameRuleError):
            MultiClauseApnapPlan.from_clauses([clause1, clause1])
        with self.assertRaises(GameRuleError):
            engine._issue_multi_clause_apnap(
                clauses=[{"op": "life", "player": "A", "delta": 1}],
                continuation={"stack_ref": item.ref, "effects": [], "destination": "graveyard"},
            )

        engine._issue_multi_clause_apnap(
            clauses=[clause1, clause2],
            continuation={
                "stack_ref": item.ref,
                "effects": [],
                "destination": "graveyard",
                "note": "CR 608.2e multi-clause test",
                "semantic_frame": engine._semantic_frame(item, instruction_pointer=0),
            },
        )

        # Clause 1 collects in APNAP order B -> C -> A; nothing moves until A answers.
        first_picks = {"B": b_creatures[0], "C": c_creatures[0], "A": a_creatures[0]}
        for idx, seat in enumerate(("B", "C", "A")):
            current = engine.state.pending_decision
            self.assertIsNotNone(current)
            self.assertEqual([seat], current.actors)
            if idx == 0:
                cap = self.cap_for(engine, "B")
                with self.assertRaises(PermissionDenied):
                    engine.permissions.authorize(
                        token=cap, principal="pilot:A", action="choose", payload={}
                    )
            current.responses[seat] = {"cards": [first_picks[seat].ref]}
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            engine._complete_apnap_choice(current)
            if idx < 2:
                # Simultaneous rule: none leave battlefield before final seat answers clause 1.
                for picked in first_picks.values():
                    self.assertEqual("battlefield", picked.zone)

        # After clause 1 commits simultaneously, all 3 clause-1 picks are in graveyard.
        for picked in first_picks.values():
            self.assertEqual("graveyard", picked.zone)

        # Clause 2 is now live on the stabilized post-clause-1 board:
        # B sees ONLY b_creatures[1]; C has 0 creatures and is auto-skipped; A sees ONLY a_creatures[1].
        d2_b = engine.state.pending_decision
        self.assertIsNotNone(d2_b)
        self.assertEqual(["B"], d2_b.actors)
        self.assertEqual([b_creatures[1].ref], d2_b.payload_by_actor["B"]["options"])
        self.assertNotIn(b_creatures[0].ref, d2_b.payload_by_actor["B"]["options"])
        d2_b.responses["B"] = {"cards": [b_creatures[1].ref]}
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._complete_apnap_choice(d2_b)

        # C was automatically skipped (0 creatures remaining), so next actor is A.
        d2_a = engine.state.pending_decision
        self.assertIsNotNone(d2_a)
        self.assertEqual(["A"], d2_a.actors)
        self.assertEqual([a_creatures[1].ref], d2_a.payload_by_actor["A"]["options"])
        # Clause 2 still has not mutated B's second creature before A answers.
        self.assertEqual("battlefield", b_creatures[1].zone)

        d2_a.responses["A"] = {"cards": [a_creatures[1].ref]}
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._complete_apnap_choice(d2_a)

        # Both remaining creatures sacrificed simultaneously in clause 2.
        self.assertEqual("graveyard", b_creatures[1].zone)
        self.assertEqual("graveyard", a_creatures[1].zone)
        self.assertIsNone(engine.state.pending_decision)

    def test_b1w9_608_2e_multi_clause_hand_privacy_and_state_hash_determinism(self):
        from quorune.model import GameState

        session, engine = self.make_engine(608904, players=2)
        engine.state.active_player = "B"
        item = self.put_spell_on_stack(engine, "A", "Chaos Warp", ref="S-b1w9-priv")
        hand_pred = ObjectQuerySpec(zones=("hand",)).to_dict()
        clauses = [
            {
                "op": "choose_cards_apnap",
                "actor": "A",
                "players": "all",
                "zone": "hand",
                "predicate": hand_pred,
                "count": 1,
                "then": "discard",
                "hidden": True,
                "prompt": "First discard",
            },
            {
                "op": "choose_cards_apnap",
                "actor": "A",
                "players": "all",
                "zone": "hand",
                "predicate": hand_pred,
                "count": 1,
                "then": "discard",
                "hidden": True,
                "prompt": "Second discard",
            },
        ]
        # Save exact initial state so we can verify deterministic round-trip & replay.
        initial_dict = copy.deepcopy(engine.state.to_dict())
        initial_hash = authoritative_state_hash(engine.state)
        self.assertEqual(initial_hash, authoritative_state_hash(GameState.from_dict(initial_dict)))

        def run_sequence(eng):
            eng._issue_multi_clause_apnap(
                clauses=clauses,
                continuation={
                    "stack_ref": item.ref,
                    "effects": [],
                    "destination": "graveyard",
                    "note": "private multi-clause",
                    "semantic_frame": eng._semantic_frame(item, instruction_pointer=0),
                },
            )
            discarded: list[tuple[str, str]] = []
            for _clause_idx in range(2):
                for seat in ("B", "A"):
                    d = eng.state.pending_decision
                    self.assertIsNotNone(d)
                    self.assertEqual([seat], d.actors)
                    self.assertEqual("actor_private", d.continuation["selection"]["visibility"])
                    self.assertEqual({}, d.payload_by_actor[seat]["prior_public_choices"])
                    first_opt = d.payload_by_actor[seat]["options"][0]
                    discarded.append((seat, first_opt))
                    d.responses[seat] = {"cards": [first_opt]}
                    eng.permissions.invalidate_current()
                    eng.state.pending_decision = None
                    eng._complete_apnap_choice(d)
            return discarded

        first_discarded = run_sequence(engine)
        final_hash = authoritative_state_hash(engine.state)
        restored = GameState.from_dict(copy.deepcopy(engine.state.to_dict()))
        self.assertEqual(final_hash, authoritative_state_hash(restored))
        first_zones = {
            seat: {
                "hand": [engine.state.cards[oid].ref for oid in engine.state.players[seat].zones["hand"]],
                "graveyard": [engine.state.cards[oid].ref for oid in engine.state.players[seat].zones["graveyard"]],
            }
            for seat in ("A", "B")
        }

        # Replay from the exact saved initial GameState produces identical zones and discards.
        engine.state = GameState.from_dict(copy.deepcopy(initial_dict))
        engine.permissions.state = engine.state
        second_discarded = run_sequence(engine)
        second_zones = {
            seat: {
                "hand": [engine.state.cards[oid].ref for oid in engine.state.players[seat].zones["hand"]],
                "graveyard": [engine.state.cards[oid].ref for oid in engine.state.players[seat].zones["graveyard"]],
            }
            for seat in ("A", "B")
        }
        self.assertEqual(first_discarded, second_discarded)
        self.assertEqual(first_zones, second_zones)
        # A has 2 discarded cards + the finished Chaos Warp spell (CR 608.2n).
        self.assertEqual(3, len(first_zones["A"]["graveyard"]))
        self.assertEqual(2, len(first_zones["B"]["graveyard"]))
        self.assertEqual("graveyard", engine.state.cards[item.card_object_id].zone)

    # ------------------------------------------------------------------
    # CR 608.2f — simultaneous vs individual & resolving-controller order
    # ------------------------------------------------------------------
    def test_b1w9_608_2f_processing_mode_declaration_defaults_and_rejections(self):
        # Default when omitted is simultaneous (CR 608.2f).
        default_decl = declare_action_processing({"op": "damage", "amount": 2})
        self.assertEqual(MultiObjectProcessingMode.SIMULTANEOUS, default_decl.mode)
        self.assertIsNone(default_decl.non_simultaneous_reason)
        self.assertEqual({"processing_mode": "simultaneous"}, default_decl.to_dict())

        # Explicit individual requires a nonempty reason.
        ind_decl = declare_action_processing(
            {
                "op": "exile_top_and_damage",
                "processing_mode": "individual",
                "non_simultaneous_reason": "Cannot exile top card of library multiple times simultaneously",
            }
        )
        self.assertEqual(MultiObjectProcessingMode.INDIVIDUAL, ind_decl.mode)
        self.assertEqual(ind_decl, ActionProcessingDeclaration.from_dict(ind_decl.to_dict()))

        # Invalid declarations fail closed with GameRuleError.
        with self.assertRaises(GameRuleError):
            declare_action_processing({"processing_mode": "individual"})
        with self.assertRaises(GameRuleError):
            declare_action_processing({"processing_mode": "individual", "non_simultaneous_reason": "   "})
        with self.assertRaises(GameRuleError):
            declare_action_processing(
                {"processing_mode": "simultaneous", "non_simultaneous_reason": "should not be set"}
            )
        with self.assertRaises(GameRuleError):
            declare_action_processing({"processing_mode": "sequential_maybe"})

    def test_b1w9_608_2f_primary_apnap_and_secondary_controller_order_skips_eliminated(self):
        subjects = (
            AffectedActionSubject(ref="pB", affected_player="B", kind="player"),
            AffectedActionSubject(ref="c_a1", affected_player="A", kind="object"),
            AffectedActionSubject(ref="c_d1", affected_player="D", kind="object"),
            AffectedActionSubject(ref="c_c1", affected_player="C", kind="object"),
            AffectedActionSubject(ref="pC", affected_player="C", kind="player"),
            AffectedActionSubject(ref="c_a2", affected_player="A", kind="object"),
        )
        # Active player C; D eliminated.
        apnap = ["C", "A", "B"]
        groups = group_affected_subjects_by_apnap(subjects, apnap)
        self.assertEqual(["C", "A", "B"], [seat for seat, _ in groups])
        self.assertEqual(
            ["C", "A"],
            [seat for seat, _ in pending_relative_order_groups(subjects, apnap)],
        )

        resolved = resolve_relative_action_order(
            subjects,
            apnap_order=apnap,
            controller_orders={"C": ["pC", "c_c1"], "A": ["c_a2", "c_a1"]},
        )
        self.assertEqual(
            ["pC", "c_c1", "c_a2", "c_a1", "pB"],
            [item.ref for item in resolved],
        )

        # Duplicate subject ref rejected.
        with self.assertRaises(GameRuleError):
            group_affected_subjects_by_apnap(
                (
                    AffectedActionSubject(ref="dup", affected_player="A"),
                    AffectedActionSubject(ref="dup", affected_player="B"),
                ),
                apnap,
            )
        # Invalid permutation (missing, duplicate, foreign) rejected.
        for bad_order in (["pC"], ["pC", "pC"], ["pC", "c_a1"]):
            with self.assertRaises(GameRuleError):
                resolve_relative_action_order(
                    subjects, apnap_order=apnap, controller_orders={"C": bad_order}
                )

    def test_b1w9_608_2f_live_resolving_controller_orders_multiple_subjects_per_player(self):
        _, engine = self.make_engine(608905, players=3)
        # Active player is B, while resolving controller is A (distinct seat!).
        engine.state.active_player = "B"
        self.assertEqual(["B", "C", "A"], engine.apnap_order())

        item = self.put_spell_on_stack(engine, "A", "Chaos Warp", ref="S-b1w9-rel")
        b1, b2 = self.put_creatures_on_battlefield(engine, "B", 2)
        c1, c2 = self.put_creatures_on_battlefield(engine, "C", 2)
        subjects = (
            AffectedActionSubject(ref=b1.ref, affected_player="B", kind="object"),
            AffectedActionSubject(ref="player:B", affected_player="B", kind="player"),
            AffectedActionSubject(ref=b2.ref, affected_player="B", kind="object"),
            AffectedActionSubject(ref=c1.ref, affected_player="C", kind="object"),
            AffectedActionSubject(ref=c2.ref, affected_player="C", kind="object"),
        )
        paused = engine._issue_relative_order_choice(
            resolving_controller="A",
            subjects=subjects,
            continuation={
                "stack_ref": item.ref,
                "effects": [],
                "destination": "graveyard",
                "note": "CR 608.2f relative order",
            },
        )
        self.assertIsNone(paused)

        # First bucket is active player B's subjects, prompted to resolving controller A!
        d1 = engine.state.pending_decision
        self.assertIsNotNone(d1)
        self.assertEqual(["A"], d1.actors)
        self.assertEqual(
            APNAP_RELATIVE_ORDER_OPERATION_ID,
            d1.continuation["selection"]["operation_id"],
        )
        self.assertEqual("B", d1.payload_by_actor["A"]["affected_player"])

        # Negative: affected player B cannot answer — only resolving controller A may!
        cap_a = self.cap_for(engine, "A")
        with self.assertRaises(PermissionDenied):
            engine.permissions.authorize(
                token=cap_a, principal="pilot:B", action="choose", payload={}
            )

        # Negative: malformed permutation rejected without losing pending state.
        bad_decision = copy.deepcopy(d1)
        bad_decision.responses["A"] = {"order": [b1.ref, b1.ref, b2.ref]}
        with self.assertRaises(GameRuleError):
            engine._complete_relative_order_choice(bad_decision)

        # Negative: tampered APNAP order rejected.
        engine.state.active_player = "C"
        tampered = copy.deepcopy(d1)
        tampered.responses["A"] = {"order": [b2.ref, "player:B", b1.ref]}
        with self.assertRaises(GameRuleError):
            engine._complete_relative_order_choice(tampered)
        engine.state.active_player = "B"

        # Valid ordering for B's bucket advances to C's bucket.
        d1.responses["A"] = {"order": [b2.ref, "player:B", b1.ref]}
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        next_step = engine._complete_relative_order_choice(d1)
        self.assertIsNone(next_step)

        d2 = engine.state.pending_decision
        self.assertIsNotNone(d2)
        self.assertEqual(["A"], d2.actors)
        self.assertEqual("C", d2.payload_by_actor["A"]["affected_player"])

        # Complete C's bucket via delegated APNAP hook.
        d2.responses["A"] = {"order": [c2.ref, c1.ref]}
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        final_order = engine._complete_relative_order_choice(d2)
        self.assertIsNotNone(final_order)
        self.assertEqual(
            [b2.ref, "player:B", b1.ref, c2.ref, c1.ref],
            [entry.ref for entry in final_order],
        )
        self.assertIsNone(engine.state.pending_decision)

        # Verify _complete_delegated_apnap_choice dispatches cleanly as well.
        paused_again = engine._issue_relative_order_choice(
            resolving_controller="A",
            subjects=(
                AffectedActionSubject(ref=c1.ref, affected_player="C", kind="object"),
                AffectedActionSubject(ref=c2.ref, affected_player="C", kind="object"),
            ),
            continuation={"stack_ref": item.ref, "effects": [], "destination": "graveyard"},
        )
        self.assertIsNone(paused_again)
        d_del = engine.state.pending_decision
        d_del.responses["A"] = {"order": [c1.ref, c2.ref]}
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        self.assertTrue(
            engine._complete_delegated_apnap_choice(d_del, APNAP_RELATIVE_ORDER_OPERATION_ID)
        )
        self.assertIsNone(engine.state.pending_decision)


if __name__ == "__main__":
    unittest.main()
