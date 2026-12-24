"""Recovered regression cases from test_morph_rules."""
import scenario_protocol_fixture as scenario
from tests.test_morph_rules import (
    CardInstance,
    ContinuousOperation,
    DISGUISE_CAST_METHOD,
    GameRuleError,
    Layer,
    ResolutionEffectSource,
    authoritative_state_hash,
    checkpoint_envelope,
    commit_turn_face_up,
    create_resolution_continuous_effect,
    focused_card_database,
    json,
    keep_all,
    load_default_capability_registry,
    load_fixture_decks,
    make_session,
    mock,
    register_generated_programs,
    tempfile,
    unittest,
)


class FixedManaMorphRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()
        cls.prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        cls.prepared_rules_by_players.clear()
        cls.db.close()
        cls.temporary.cleanup()

    def session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
            prepared_rules_by_players=self.prepared_rules_by_players,
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine.state.priority_player = None
        session.engine.state.priority_passes = []
        session.commands.clear()
        session.decisions.clear()
        return session

    def add_card(
        self,
        session,
        *,
        name: str,
        ref: str,
        zone: str = "hand",
        seat: str = "B",
        promote_exact_capability_declarations: bool = False,
    ):
        engine = session.engine
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            acquired_control_turn_count=-1,
            known_to=[seat] if zone in {"hand", "library"} else list(engine.seats),
            revealed_to=[] if zone in {"hand", "library"} else list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=promote_exact_capability_declarations,
        )
        return card

    @staticmethod
    def prepare_priority(session, seat: str = "B") -> None:
        engine = session.engine
        engine.state.active_player = seat
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
        engine.state.priority_passes = []
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.permissions.invalidate_current()
        engine._grant_priority(seat)
        engine.pump()

    @staticmethod
    def resolve_spell_with_passes(session, card) -> None:
        for _ in range(12):
            if card.zone != "stack":
                return
            principal = session.pending_principals()[0]
            result = session.act(principal, {"action_id": "pass"})
            if not result.ok:
                raise AssertionError(result.summary)
        raise AssertionError("Face-down spell did not resolve")

    def cast_face_down(self, session, card, *, method: str) -> None:
        action = next(
            value
            for value in session.engine._priority_action_hints(
                card.controller
            )["actions"]
            if value["id"] == f"cast-{method}:{card.ref}"
        )
        result = scenario.accepted_action(self, session.act,
            f"pilot:{card.controller}",
            {"action_id": action["id"]},
        )
        self.resolve_spell_with_passes(session, card)
        self.assertEqual("battlefield", card.zone)
        self.assertTrue(card.face_down)

    def test_disguise_stale_method_or_lost_ability_never_reveals_or_pays(self):
        session = self.session(528004, players=4)
        engine = session.engine
        card = self.add_card(session, name="Riftburst Hellion", ref="DISGUISE-AUTH")
        engine.state.players["B"].mana_pool.update({"G": 2, "C": 7})
        self.prepare_priority(session)
        self.cast_face_down(session, card, method=DISGUISE_CAST_METHOD)
        card = engine.state.cards[card.object_id]
        from quorune.rules.morph_actions import build_turn_face_up_offers

        offer = next(
            row.to_dict() for row in build_turn_face_up_offers(engine, "B", card)
            if row.to_dict()["requirements"].get("G") == 2
        )
        self.assertEqual(DISGUISE_CAST_METHOD, offer["method"])

        def reject(response):
            before = authoritative_state_hash(engine.state)
            with mock.patch.object(engine, "_pay_for_cost") as pay:
                with self.assertRaises(GameRuleError):
                    commit_turn_face_up(engine, seat="B", response=response)
                pay.assert_not_called()
            self.assertEqual(before, authoritative_state_hash(engine.state))
            self.assertTrue(card.face_down)
            for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                packet = session.packet(principal, full=True)
                self.assertNotIn(card.printed_name, json.dumps(packet))

        reject({**offer, "method": "morph"})
        reject({**offer, "proposal_fingerprint": "0" * 64})
        removed = create_resolution_continuous_effect(
            engine,
            source=ResolutionEffectSource(stack_ref="test:disguise-ability-loss"),
            targets=(card,),
            layer=Layer.ABILITY,
            sublayer="6",
            operations=(ContinuousOperation("remove_all_abilities"),),
        )
        self.assertIsNotNone(removed)
        reject(offer)

    def test_hybrid_turn_up_chooses_between_live_prices_after_cast_and_reload(self):
        import test_bound_effect_programs as bound

        session = self.session(528049)
        card = self.add_card(session, name="Dog Walker", ref="LATE-HYBRID")
        session.state.players["B"].mana_pool.update({"C": 3, "R": 2, "W": 2})
        self.prepare_priority(session)
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()
        cast = scenario.accepted_action(self, session.act, "pilot:B", {
            "action_id": "cast-disguise:" + card.ref, "pay": "manual", "payment": {"C": 3},
        })
        self.resolve_spell_with_passes(session, card)
        self.assertTrue(card.face_down)
        checkpoint = authoritative_state_hash(session.state)
        for red in range(3):
            with self.subTest(red=red):
                branch = bound.BoundEffectProgramRuntimeTests.replay(self, session, load=True)
                self.assertEqual(checkpoint, authoritative_state_hash(branch.state))
                rows = [row for row in branch.engine._priority_action_hints("B")["actions"]
                        if row["id"].startswith("turn-face-up:" + card.ref)]
                self.assertEqual(3, len(rows))
                by_red = {row["requirements"]["R"]: row for row in rows}
                self.assertEqual({0, 1, 2}, set(by_red))
                selected = by_red[red]
                self.assertEqual(2 - red, selected["requirements"]["W"])
                for seat in "ACD":
                    view = json.dumps(branch.packet("pilot:" + seat, full=True))
                    self.assertNotIn(card.printed_name, view)
                    self.assertNotIn(selected["id"], view)
                # A different legal option is still the wrong payment for this action.
                wrong = {"W": 2} if red else {"R": 2}
                rejected = scenario.rejected_action_without_message(self, branch.act, "pilot:B", {
                    "action_id": selected["id"], "pay": "manual", "payment": wrong,
                })
                self.assertEqual(checkpoint, authoritative_state_hash(branch.state))
                accepted = branch.act("pilot:B", {"action_id": selected["id"], "pay": "auto"})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertFalse(branch.state.cards[card.object_id].face_down)
                pool = branch.state.players["B"].mana_pool
                self.assertEqual((2 - red, red), (pool.get("R", 0), pool.get("W", 0)))
                self.assertEqual(1, len(branch.state.stack))
                bound.BoundEffectProgramRuntimeTests.replay(self, branch, load=True)
        self.assertEqual(checkpoint, authoritative_state_hash(session.state))
