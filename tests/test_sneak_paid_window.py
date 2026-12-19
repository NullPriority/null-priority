"""CR 702.188a and 702.190a–b. Return payments and casting permission."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import load_fixture_decks
import test_fixed_combat_entry_keyword_lifecycles as combat_entries
from quorune.cast_lifecycles import compile_fixed_cast_lifecycle
from quorune.compiled_cast_lifecycles import sneak_window_is_current as sneak_window
from quorune.model import CombatState
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.action_proposals import CastCostOption
from quorune.rules.capabilities import load_default_capability_registry
from unittest.mock import patch
from quorune.cast_timing import CastTimingPermission, commander_target_cast_requirement
from quorune.rules.casting import lifecycle_costs, proposal


class PaidTimingTests(unittest.TestCase):
    def test_only_declared_blockers_on_the_casters_turn_open_the_window(self):
        state = SimpleNamespace(
            active_player="A", phase="combat", step="declare_blockers",
            combat=CombatState(attackers_declared=True, blockers_declared=True),
        )
        self.assertTrue(sneak_window(state, "A"))
        for opponent in ("B", "C", "D"):
            self.assertFalse(sneak_window(state, opponent))
        state.combat.blockers_declared = False
        self.assertFalse(sneak_window(state, "A"))
        state.combat.blockers_declared = True
        for step in ("declare_attackers", "combat_damage", "end_of_combat"):
            state.step = step
            self.assertFalse(sneak_window(state, "A"))
        state.step = "declare_blockers"
        state.combat = None
        self.assertFalse(sneak_window(state, "A"))

    def test_timing_filters_follow_lifecycle_even_with_composed_option_ids(self):
        def option(text, identifier):
            spec = compile_fixed_cast_lifecycle(
                material_line=text, oracle_line=text, line_index=0,
            )
            self.assertIsNotNone(spec)
            return CastCostOption.from_dict({**spec.fixed_cost_option(), "id": identifier})

        paid = option("Sneak {1}{B}", "composed-sneak")
        web = option("Web-slinging {1}{G}", "composed-web")
        ordinary = CastCostOption("normal", "normal", {"GENERIC": 4})
        misleading = CastCostOption("sneak", "alternate", {"B": 1})
        options = (web, paid, ordinary, misleading)
        for normal_ok, sneak_ok, expected in (
            (False, False, ()),
            (False, True, (paid,)),
            (True, False, (web, ordinary, misleading)),
            (True, True, options),
        ):
            with self.subTest(normal=normal_ok, sneak=sneak_ok):
                state = SimpleNamespace(
                    active_player="A", phase="combat", step="declare_blockers",
                    combat=CombatState(attackers_declared=True, blockers_declared=sneak_ok),
                    config=SimpleNamespace(strict_timing=True), stack=[],
                )
                host = SimpleNamespace(state=state)
                card = SimpleNamespace(owner="A")
                spec = compile_fixed_cast_lifecycle(
                    material_line="Sneak {1}{B}", oracle_line="Sneak {1}{B}", line_index=0,
                )
                flash = (CastTimingPermission(),) if normal_ok else ()
                with (
                    patch.object(lifecycle_costs, "compiled_fixed_cast_lifecycle_specs", return_value=(spec,)),
                    patch("quorune.compiled_cast_lifecycles.compiled_fixed_cast_lifecycle_spec", return_value=spec),
                    patch("quorune.compiled_cast_timing.compiled_mana_surcharge_flash_spec", return_value=None),
                    patch("quorune.rules.casting.offering_costs.compiled_offering_spec", return_value=None),
                    patch("quorune.rules.casting.offering_costs.offering_timing_permissions", return_value=()),
                    patch("quorune.compiled_cast_timing.owned_off_battlefield_flash_permissions", return_value=()),
                    patch.object(proposal, "compiled_cast_timing_permissions", return_value=flash),
                    patch.object(proposal, "static_cast_timing_permissions", return_value=()),
                    patch.object(proposal, "_temporary_spell_permissions", return_value=()),
                ):
                    permissions = proposal._combined_cast_timing_permissions(
                        host, "A", card, face={}, face_name=None, face_down=False,
                    )
                    requirement = commander_target_cast_requirement(state, "A", "Creature", permissions)
                    ordinary_branch, alternative = proposal._ordinary_branch(card, None, None, requirement)
                    actual = ()
                    if ordinary_branch is not None or alternative:
                        schema = lifecycle_costs.with_fixed_cast_lifecycle_costs(
                            host, card, {}, suppress_source_costs=False, actor="A",
                        )
                        available = tuple(
                            opt for opt in options if opt is not paid or schema["alternate_costs"]
                        )
                        actual = proposal._eligible_prices(
                            host, "A", card, {}, "Creature", available, ordinary_branch,
                            masked=False, ignore=False, hint=True,
                        )
                self.assertEqual(expected, actual)


class PaidReturnRuntimeTests(unittest.TestCase):
    # Use the existing focused DB and setup helpers without inheriting its tests.
    session = combat_entries.FixedCombatEntryKeywordLifecycleRuntimeTests.session
    add_card = combat_entries.FixedCombatEntryKeywordLifecycleRuntimeTests.add_card
    resolve = staticmethod(combat_entries.FixedCombatEntryKeywordLifecycleRuntimeTests.resolve_stack_with_passes)
    cast_action = staticmethod(combat_entries.FixedCombatEntryKeywordLifecycleRuntimeTests.cast_action)
    prepare_main = staticmethod(combat_entries.FixedCombatEntryKeywordLifecycleRuntimeTests.prepare_main)

    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.db = combat_entries.focused_database(temporary.name)
        cls.addClassCleanup(cls.db.close)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()
        cls.prepared_rules_by_players = {}

    def assert_replay(self, session):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "paid-return"
            session.save(path)
            receipt = replay_record(path, self.db, verify=True)
        self.assertTrue(receipt["ok"], receipt)
        self.assertEqual(authoritative_state_hash(session.state), receipt["final_state_hash"])

    def deny(self, session, command):
        before = authoritative_state_hash(session.state)
        result = session.act("pilot:A", command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))

    def blockers(self, seed, *, active="A", target="C", step="declare_blockers"):
        session = self.session(seed, players=4)
        engine = session.engine
        spell = self.add_card(engine, name="Generic Sneak Adept", ref="paid-sneak")
        attacker = self.add_card(
            engine, name="Generic Returning Attacker", ref="sneak-attacker",
            seat=active, zone="battlefield",
        )
        idle = self.add_card(
            engine, name="Generic Returning Attacker", ref="sneak-idle", zone="battlefield",
        )
        idle.tapped = True
        self.add_card(engine, name="Generic Web-Slinging Adept", ref="sneak-private", seat="D")
        attacker.attacking = target
        state = engine.state
        state.active_player = active
        state.started = True
        state.phase = "combat"
        state.step = step
        state.combat = CombatState(
            attackers_declared=True, blockers_declared=True, had_attacking_creature=True,
            attackers={attacker.object_id: target},
            attack_target_context={attacker.object_id: {
                "target": target, "kind": "player", "defending_player": target,
            }},
            defending_players=[target],
        )
        # Both prices are affordable. Mana shortage must not hide the timing bug.
        state.players["A"].mana_pool.update({"C": 10, "B": 8})
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(state)
        session.commands.clear()
        session.decisions.clear()
        return session, spell, attacker, idle

    def test_native_paid_sneak_preserves_recipient_and_rejects_full_price_atomically(self):
        session, spell, attacker, idle = self.blockers(70219061)
        import json

        for seat in ("A", "B", "C"):
            self.assertNotIn("sneak-private", json.dumps(session.packet("pilot:" + seat, full=True)))
        action = self.cast_action(session.engine, spell)
        self.assertEqual(["sneak"], [row["id"] for row in action["cost_options"]])
        command = {"action_id": action["id"], "pay": "auto"}
        self.deny(session, {**command, "cost_option": "normal"})
        self.deny(session, {**command, "cost_option": "sneak", "return_cards": [idle.ref]})
        self.deny(session, {
            **command, "cost_option": "sneak", "return_cards": [attacker.ref, attacker.ref],
        })
        result = session.act("pilot:A", {
            **command, "cost_option": "sneak", "return_cards": [attacker.ref],
        })
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("hand", session.state.cards[attacker.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[idle.object_id].zone)
        self.resolve(session)
        entered = session.state.cards[spell.object_id]
        self.assertEqual(("battlefield", True, "C"), (entered.zone, entered.tapped, entered.attacking))
        self.assertEqual("C", session.state.combat.attackers[entered.object_id])
        self.assertNotIn(attacker.object_id, session.state.combat.attackers)
        self.assert_replay(session)

    def test_unpayable_sneak_never_leaves_ordinary_cost_available(self):
        session, spell, attacker, _ = self.blockers(70219065)
        self.assertEqual("sneak", self.cast_action(session.engine, spell)["cost_options"][0]["id"])
        session.engine.move_card(attacker.object_id, "graveyard", log=False)
        session.engine.permissions.invalidate_current()
        actions = session.engine._priority_action_hints("A")["actions"]
        self.assertFalse(any(
            action.get("action") == "cast" and action.get("card") == spell.ref
            for action in actions
        ))

    def test_other_turn_and_later_step_never_offer_full_price_or_sneak(self):
        for index, (active, step) in enumerate((("B", "declare_blockers"), ("A", "combat_damage"))):
            with self.subTest(active=active, step=step):
                session, spell, _, _ = self.blockers(70219062 + index, active=active, step=step)
                actions = session.engine._priority_action_hints("A")["actions"]
                self.assertFalse(any(
                    action.get("action") == "cast" and action.get("card") == spell.ref
                    for action in actions
                ))

    def test_main_phase_preserves_full_price_without_attacking_entry(self):
        session = self.session(70219064)
        spell = self.add_card(session.engine, name="Generic Sneak Adept", ref="ordinary-sneak")
        session.state.players["A"].mana_pool.update({"C": 10, "B": 8})
        self.prepare_main(session)
        action = self.cast_action(session.engine, spell)
        self.assertEqual(["normal"], [row["id"] for row in action["cost_options"]])
        result = session.act("pilot:A", {
            "action_id": action["id"], "cost_option": "normal", "pay": "auto",
        })
        self.assertTrue(result.ok, result.summary)
        self.resolve(session)
        entered = session.state.cards[spell.object_id]
        self.assertEqual("battlefield", entered.zone)
        self.assertFalse(entered.tapped)
        self.assertFalse(entered.attacking)

    def test_web_slinging_rejects_untapped_or_foreign_payment_then_returns_only_the_selected_creature(self):
        session = self.session(70218861, players=4)
        engine = session.engine
        spell = self.add_card(engine, name="Generic Web-Slinging Adept", ref="paid-web")
        cards = [
            self.add_card(engine, name="Generic Returning Attacker", ref=ref, seat=seat, zone="battlefield")
            for ref, seat in (("ready", "A"), ("foreign", "C"), ("paid", "A"))
        ]
        ready, foreign, paid = cards
        foreign.tapped = paid.tapped = True
        session.state.players["A"].mana_pool.update({"C": 1, "G": 1})
        self.prepare_main(session)
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()
        action = self.cast_action(engine, spell)
        command = {"action_id": action["id"], "cost_option": "web-slinging", "pay": "auto"}
        for refs in ([ready.ref], [foreign.ref], [paid.ref, ready.ref]):
            self.deny(session, {**command, "return_cards": refs})
        result = session.act("pilot:A", {**command, "return_cards": [paid.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(["battlefield", "battlefield", "hand"], [
            session.state.cards[card.object_id].zone for card in cards
        ])
        self.resolve(session)
        entered = session.state.cards[spell.object_id]
        self.assertEqual("battlefield", entered.zone)
        self.assertFalse(entered.attacking)
        self.assert_replay(session)
