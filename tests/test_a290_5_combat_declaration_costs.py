"""Recovered regression cases from test_combat_declaration_costs."""
import scenario_protocol_fixture as scenario
from tests.test_combat_declaration_costs import (
    CombatState,
    Path,
    _TAP_COLORLESS_ABILITY,
    authoritative_state_hash,
    checkpoint_envelope,
    compiled_declaration_fragments,
    keep_all,
    load_assets,
    load_default_capability_registry,
    make_session,
    replay_record,
    tempfile,
    unittest,
)
from native_database_fixture import native_database_teardown


class CombatDeclarationCostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_combat_session(self, seed: int, *, players: int = 3):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def creature(
        engine,
        seat: str,
        name: str,
        *,
        oracle_text: str = "",
        keywords: tuple[str, ...] = (),
        power: str = "2",
        activated_ability: dict | None = None,
    ):
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={
                "type_line": "Token Creature — Test",
                "oracle_text": oracle_text,
                "ability_fragments": compiled_declaration_fragments(
                    name,
                    oracle_text,
                ),
                "power": power,
                "toughness": "2",
                **(
                    {"activated_abilities": [activated_ability]}
                    if activated_ability is not None
                    else {}
                ),
            },
            temporary_keywords=keywords,
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    @staticmethod
    def colorless_land(engine, seat: str, _label: str):
        ref = engine.create_token(
            seat,
            # Ghost Town is present in the compact CI fixture and has an
            # ordinary tap-for-colorless mode. Call-site labels keep multiple
            # sources readable even though token copies share a printed name.
            name="Ghost Town",
            characteristics={
                "type_line": "Token Land",
                "oracle_text": "{T}: Add {C}.",
                "activated_abilities": [_TAP_COLORLESS_ABILITY],
            },
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    @staticmethod
    def prison(engine, seat: str, name: str, cost: str = "{2}"):
        oracle_text = (
            "Creatures can't attack you unless their controller "
            f"pays {cost} for each creature they control that's "
            "attacking you."
        )
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={
                "type_line": "Token Enchantment",
                "oracle_text": oracle_text,
                "ability_fragments": compiled_declaration_fragments(
                    name,
                    oracle_text,
                ),
            },
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    def test_cr118_manual_sources_are_optional_unique_and_controlled_at_payment(self):
        session = self.make_combat_session(508010417)
        engine = session.engine
        attacker = self.creature(engine, "A", "Manual payer", keywords=("Haste",))
        self.prison(engine, "B", "Tax", "{2}")
        first = self.colorless_land(engine, "A", "First source")
        second = self.colorless_land(engine, "A", "Second source")
        foreign = self.colorless_land(engine, "C", "Foreign source")
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)

        def command(*lands):
            return {
                "a": "attack", "atk": {attacker.ref: "B"}, "pay": "manual",
                "mana": [{"source": land.ref, "bundle": {"C": 1}} for land in lands],
                "payment": {"C": 2},
            }

        before = authoritative_state_hash(session.state)
        for lands in ((), (first,), (first, first), (first, foreign)):
            with self.subTest(sources=[land.ref for land in lands]):
                result = scenario.rejected_action_without_message(self, session.act, "pilot:A", command(*lands))
                self.assertEqual(before, authoritative_state_hash(session.state))
                self.assertFalse(session.commands)

        accepted = scenario.accepted_action(self, session.act, "pilot:A", command(second, first))
        for land in (first, second):
            self.assertTrue(session.state.cards[land.object_id].tapped)
        self.assertFalse(session.state.cards[foreign.object_id].tapped)
        event = next(row for row in reversed(session.state.events) if row.code == "combat.attack")
        self.assertEqual(2, event.details["payment"]["C"])
        self.assertEqual(command(second, first)["mana"], event.details["mana_sources"])
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "manual-cost-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(1, replay["commands"])
