"""Focused rw-703 tests for CR 703 Turn-Based Actions.

Includes regression tests for the CR 703.4p / 514.2 cleanup fix where
same-turn delayed triggers (death return, experience on death, watched death
counter draw, spell-cast watchers, watched combat draw, and controlled combat
token/monarch triggers) must expire during cleanup before cleanup SBAs and any
CR 514.3a cleanup priority window — not wait until the next turn's
``begin_turn`` increments ``turn_sequence``.

Honest promotion status: none of the 7 assigned rules (703.1, 703.2, 703.3,
703.4h, 703.4i, 703.4j, 703.4p) are promoted here because 703.4h/i/j/p retain
real upstream gaps mirroring blocked CR 507.1, 508.1, 509.1, and 514.2.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from common import add_fixture_permanent, keep_all, load_assets, make_session
from quorune import CommanderEngine, GameConfig
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.delayed_object_model import (
    TARGET_DEATH_RETURN_CONDITION,
    TARGET_DEATH_RETURN_EVENT,
)
from quorune.engine import TURN_STEPS
from quorune.event_spell_copy_model import NEXT_CAST_COPY_FIELD, NextCastCopySpec
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.controlled_combat_tokens import COMBAT_TOKEN_FIELD
from quorune.rules.experience_target_death import (
    EVENT as TARGET_DEATH_EXPERIENCE_EVENT,
    IDENTITY as TARGET_DEATH_EXPERIENCE_IDENTITY,
)
from quorune.life_gain_watcher_model import EVENT as LIFE_GAIN_LOSS_EVENT, LABEL as LIFE_GAIN_LOSS_LABEL
from quorune.rules.same_turn_life_gain_loss import FIELD as LIFE_GAIN_LOSS_FIELD
from quorune.rules.watched_combat_draw import WATCHED_COMBAT_DRAW_FIELD
from quorune.rules.watched_death_counter_draw import (
    EVENT as WATCHED_DEATH_COUNTER_DRAW_EVENT,
    IDENTITY as WATCHED_DEATH_COUNTER_DRAW_IDENTITY,
)
from quorune.semantics import SemanticProgram
from quorune.trigger_processing import (
    expire_controlled_combat_token_triggers,
    expire_same_turn_spell_cast_triggers,
    expire_target_death_return_triggers,
    expire_watched_combat_draw_triggers,
)


class RulesRw703TurnBasedActionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.addClassCleanup(cls.db.close)

    def _session(self, seed: int, *, players: int = 4):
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
        engine.state.stack.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    def _card(self, session, owner: str, name: str):
        return next(
            card
            for card in session.state.cards.values()
            if card.owner == owner and card.is_card_object and card.printed_name == name
        )

    def _assert_replay_ok(self, session, label: str, *, min_commands: int = 1):
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / label
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertGreaterEqual(replay["commands"], min_commands)
        self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])

    def test_rw703_4p_same_turn_death_watchers_expire_before_cleanup_sba_and_replay(self):
        """CR 703.4p — Same-turn death delayed triggers expire before cleanup SBAs
        kill a creature whose until-end-of-turn toughness boost wears off."""
        session = self._session(7034101, players=4)
        engine = session.engine
        state = engine.state

        creature = self._card(session, "A", "Sai, Master Thopterist")
        engine.move_card(creature.object_id, "battlefield", controller="A", log=False)
        creature.annotations["copy_overrides"] = {
            "name": creature.printed_name,
            "type_line": "Creature — Human Artificer",
            "power": "1",
            "toughness": "0",
        }
        creature.annotations["until_end_of_turn"] = {"toughness": 1}

        identity = ContinuousObjectIdentity(creature.object_id, creature.logical_object_id)
        turn = state.turn_sequence

        dt_return = engine.schedule_delayed_trigger(
            controller="A",
            label="rw703 death return",
            event_kind=TARGET_DEATH_RETURN_EVENT,
            condition={TARGET_DEATH_RETURN_CONDITION: identity.to_dict()},
            stack_template={},
            source_object_id=creature.object_id,
            source_logical_object_id=creature.logical_object_id,
            referred_object_ids=(creature.object_id,),
            once=True,
            expires_turn_sequence=turn,
        )
        dt_exp = engine.schedule_delayed_trigger(
            controller="A",
            label="rw703 death experience",
            event_kind=TARGET_DEATH_EXPERIENCE_EVENT,
            condition={TARGET_DEATH_EXPERIENCE_IDENTITY: identity.to_dict()},
            stack_template={},
            source_object_id=creature.object_id,
            source_logical_object_id=creature.logical_object_id,
            referred_object_ids=(creature.object_id,),
            once=True,
            expires_turn_sequence=turn,
        )
        dt_counters = engine.schedule_delayed_trigger(
            controller="A",
            label="rw703 watched death counter draw",
            event_kind=WATCHED_DEATH_COUNTER_DRAW_EVENT,
            condition={WATCHED_DEATH_COUNTER_DRAW_IDENTITY: identity.to_dict()},
            stack_template={"context": {}},
            source_object_id=creature.object_id,
            source_logical_object_id=creature.logical_object_id,
            referred_object_ids=(creature.object_id,),
            once=True,
            expires_turn_sequence=turn,
        )
        # Negative control: non-expiring (expires_turn_sequence=None) watcher survives cleanup.
        dt_permanent = engine.schedule_delayed_trigger(
            controller="A",
            label="rw703 persistent delayed",
            event_kind="step.begin",
            condition={"phase": "beginning", "step": "upkeep", "player": "B"},
            stack_template={"label": "rw703 persistent delayed"},
            once=True,
            expires_turn_sequence=None,
        )

        # Force cleanup discard so we can checkpoint and replay the exact transition.
        player_a = state.players["A"]
        player_a.max_hand_size = len(player_a.zones["hand"]) - 1
        state.phase_index = TURN_STEPS.index(("ending", "cleanup"))
        engine._enter_step()

        self.assertEqual("cleanup.discard", state.pending_decision.kind)
        # Before discard finishes, CR 703.4p has not fired yet.
        self.assertTrue(dt_return.active)
        self.assertTrue(dt_exp.active)
        self.assertTrue(dt_counters.active)
        self.assertIn("until_end_of_turn", creature.annotations)

        choice = state.pending_decision.payload_by_actor["A"]["hand"][0]["id"]
        session.initial_checkpoint = checkpoint_envelope(state)
        result = session.act("pilot:A", {"a": "discard", "cards": [choice]})
        self.assertTrue(result.ok, result.summary)

        # Creature died to the toughness-0 SBA after EOT boost expired.
        self.assertEqual("graveyard", state.cards[creature.object_id].zone)
        self.assertNotIn("until_end_of_turn", state.cards[creature.object_id].annotations)

        # All three same-turn death watchers expired BEFORE the SBA death, so none triggered.
        by_id = {t.trigger_id: t for t in state.delayed_triggers}
        self.assertFalse(by_id[dt_return.trigger_id].active)
        self.assertFalse(by_id[dt_exp.trigger_id].active)
        self.assertFalse(by_id[dt_counters.trigger_id].active)
        self.assertTrue(by_id[dt_permanent.trigger_id].active)
        self.assertEqual([], list(state.stack))
        self.assertEqual(("ending", "cleanup"), (state.phase, state.step))
        self.assertEqual(turn, state.turn_sequence)
        self.assertEqual("A", state.priority_player)

        self._assert_replay_ok(session, "rw703-4p-cleanup-death-watchers", min_commands=1)

    def test_rw703_4p_all_same_turn_trigger_families_expire_in_cleanup_priority_window(self):
        """CR 703.4p — Same-turn spell-cast, life-gain, watched-combat-draw, and
        controlled-combat-token delayed triggers expire when cleanup runs, even if
        CR 514.3a grants priority before turn_sequence increments."""
        session = self._session(7034102, players=4)
        engine = session.engine
        state = engine.state
        turn = state.turn_sequence

        # Trigger a CR 514.3a cleanup priority window via a fragile token losing EOT toughness.
        fragile_ref = engine.create_token(
            "A",
            name="Fragile Witness",
            characteristics={"type_line": "Token Creature — Spirit", "power": "1", "toughness": "0"},
        )[0]
        fragile = engine._resolve_object("A", fragile_ref, zones={"battlefield"})
        fragile.annotations["until_end_of_turn"] = {"toughness": 1}

        src_perm = self._card(session, "A", "Sai, Master Thopterist")
        engine.move_card(src_perm.object_id, "battlefield", controller="A", log=False)
        watched_perm = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="rw703-watch")

        dt_cast_copy = engine.schedule_delayed_trigger(
            controller="A",
            label="rw703 cast copy",
            event_kind="spell.cast",
            condition={NEXT_CAST_COPY_FIELD: NextCastCopySpec("instant_or_sorcery").to_dict()},
            stack_template={},
            source_object_id=src_perm.object_id,
            source_logical_object_id=src_perm.logical_object_id,
            once=True,
            expires_turn_sequence=turn,
        )
        dt_life = engine.schedule_delayed_trigger(
            controller="A",
            label=LIFE_GAIN_LOSS_LABEL,
            event_kind=LIFE_GAIN_LOSS_EVENT,
            condition={LIFE_GAIN_LOSS_FIELD: 1},
            stack_template={},
            once=False,
            expires_turn_sequence=turn,
        )
        dt_combat_draw = engine.schedule_delayed_trigger(
            controller="A",
            label="rw703 combat draw",
            event_kind="damage.dealt",
            condition={
                WATCHED_COMBAT_DRAW_FIELD: 1,
                "combat": True,
                "source_object_id": watched_perm.object_id,
                "source_logical_object_id": watched_perm.logical_object_id,
            },
            stack_template={"label": "rw703 combat draw"},
            source_object_id=src_perm.object_id,
            source_logical_object_id=src_perm.logical_object_id,
            once=False,
            expires_turn_sequence=turn,
        )
        dt_combat_token = engine.schedule_delayed_trigger(
            controller="A",
            label="rw703 combat token",
            event_kind="damage.dealt",
            condition={COMBAT_TOKEN_FIELD: 1},
            stack_template={"label": "rw703 combat token"},
            once=False,
            expires_turn_sequence=turn,
        )
        # Negative control: a non-expiring trigger (expires_turn_sequence=None) stays active.
        dt_unbounded = engine.schedule_delayed_trigger(
            controller="A",
            label="rw703 unbounded step",
            event_kind="step.begin",
            condition={"phase": "beginning", "step": "upkeep", "player": "B"},
            stack_template={"label": "rw703 unbounded step"},
            once=True,
            expires_turn_sequence=None,
        )

        # Default expiry (include_current_turn=False) must NOT deactivate current-turn triggers.
        expire_same_turn_spell_cast_triggers(engine)
        expire_watched_combat_draw_triggers(engine)
        expire_controlled_combat_token_triggers(engine)
        expire_target_death_return_triggers(engine)
        self.assertTrue(dt_cast_copy.active)
        self.assertTrue(dt_life.active)
        self.assertTrue(dt_combat_draw.active)
        self.assertTrue(dt_combat_token.active)
        self.assertTrue(dt_unbounded.active)

        # Entering cleanup expires every current-turn watcher even while staying on turn N.
        state.phase_index = TURN_STEPS.index(("ending", "cleanup"))
        engine._enter_step()

        self.assertEqual(("ending", "cleanup"), (state.phase, state.step))
        self.assertEqual(turn, state.turn_sequence)
        self.assertEqual("A", state.priority_player)
        self.assertEqual("outside", state.cards[fragile.object_id].zone)
        self.assertFalse(dt_cast_copy.active)
        self.assertFalse(dt_life.active)
        self.assertFalse(dt_combat_draw.active)
        self.assertFalse(dt_combat_token.active)
        self.assertTrue(dt_unbounded.active)

    def test_rw703_1_2_3_tba_subsets_are_stackless_and_precede_priority_in_4p_replay(self):
        """CR 703.1/703.2/703.3 — Implemented untap, mana-empty, and draw TBAs happen
        automatically without using the stack, before triggers and priority, and replay."""
        session = self._session(7031203, players=4)
        engine = session.engine
        state = engine.state

        perm = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="rw703-bear")
        perm.tapped = True
        engine.semantics.put(
            SemanticProgram(
                key=f"{perm.oracle_id}:test:rw703-upkeep",
                label="rw703 upkeep trigger",
                oracle_id=perm.oracle_id,
                ability_id="test:rw703-upkeep",
                active_zone="battlefield",
                event="step.begin",
                event_condition={
                    "all": [
                        {"field": "phase", "op": "eq", "value": "beginning"},
                        {"field": "step", "op": "eq", "value": "upkeep"},
                    ]
                },
                effects=[],
            )
        )

        before = state.event_sequence
        state.phase_index = TURN_STEPS.index(("beginning", "untap"))
        engine._enter_step()

        self.assertFalse(perm.tapped)
        self.assertEqual(("beginning", "upkeep"), (state.phase, state.step))
        self.assertEqual(["rw703 upkeep trigger"], [item.label for item in state.stack])
        self.assertEqual("A", state.priority_player)
        new_events = [e for e in state.events if e.event_id > before]
        self.assertFalse(
            any(e.code == "priority.grant" and e.details.get("step") == "untap" for e in new_events)
        )

        state.players["A"].mana_pool["G"] = 2
        state.stack.clear()
        engine.pump()
        hand_before = len(state.players["A"].zones["hand"])
        session.initial_checkpoint = checkpoint_envelope(state)
        for seat in ("A", "B", "C", "D"):
            res = session.act(f"pilot:{seat}", {"a": "pass"})
            self.assertTrue(res.ok, res.summary)

        self.assertEqual(("beginning", "draw"), (state.phase, state.step))
        self.assertEqual(0, state.players["A"].mana_pool.get("G", 0))
        self.assertEqual(hand_before + 1, len(state.players["A"].zones["hand"]))
        self.assertEqual([], list(state.stack))
        self.assertEqual("A", state.priority_player)
        self._assert_replay_ok(session, "rw703-123-4p-replay", min_commands=4)

    def test_rw703_4h_commander_all_opponents_and_single_defender_profile_fails_closed(self):
        """CR 703.4h — Supported Commander assigns all active opponents automatically;
        unsupported single-defender profiles fail closed during setup."""
        with self.assertRaisesRegex(ValueError, "Unsupported Commander format profile"):
            CommanderEngine.create(
                self.db,
                {"A": self.mishra, "B": self.zimone, "C": self.mishra},
                first_player="A",
                config=GameConfig(profile="attack_left"),
            )

        session = self._session(7034081, players=4)
        engine = session.engine
        engine.state.phase_index = TURN_STEPS.index(("combat", "beginning_combat"))
        engine._enter_step()
        engine.pump()

        self.assertEqual(["B", "C", "D"], engine.state.combat.defending_players)
        self.assertEqual("A", engine.state.priority_player)

    def test_rw703_4i_4j_attack_and_block_declarations_rollback_and_replay(self):
        """CR 703.4i/703.4j — Invalid attacker/blocker declarations roll back atomically;
        valid declarations are stackless, grant priority, and replay deterministically."""
        session = self._session(7034092, players=2)
        engine = session.engine
        state = engine.state

        atk_ref = engine.create_token(
            "A",
            name="Grizzly Bears",
            characteristics={"type_line": "Token Creature — Bear", "power": "2", "toughness": "2"},
            temporary_keywords=("Haste",),
        )[0]
        blk_ref = engine.create_token(
            "B",
            name="Grizzly Bears",
            characteristics={"type_line": "Token Creature — Bear", "power": "2", "toughness": "2"},
            temporary_keywords=("Haste",),
        )[0]
        attacker = engine._resolve_object("A", atk_ref, zones={"battlefield"})
        blocker = engine._resolve_object("B", blk_ref, zones={"battlefield"})

        state.phase_index = TURN_STEPS.index(("combat", "declare_attackers"))
        engine._enter_step()
        session.initial_checkpoint = checkpoint_envelope(state)

        before_atk = authoritative_state_hash(session.state)
        bad_atk = session.act("pilot:A", {"a": "attack", "atk": {attacker.ref: "A"}})
        self.assertFalse(bad_atk.ok)
        state = session.state
        self.assertEqual(before_atk, authoritative_state_hash(state))
        self.assertFalse(state.combat.attackers_declared)

        ok_atk = session.act("pilot:A", {"a": "attack", "atk": {attacker.ref: "B"}})
        self.assertTrue(ok_atk.ok, ok_atk.summary)
        state = session.state
        self.assertEqual([], list(state.stack))
        self.assertTrue(state.cards[attacker.object_id].tapped)
        self.assertEqual("A", state.priority_player)

        for seat in ("A", "B"):
            self.assertTrue(session.act(f"pilot:{seat}", {"a": "pass"}).ok)

        state = session.state
        self.assertEqual(("combat", "declare_blockers"), (state.phase, state.step))
        before_blk = authoritative_state_hash(state)
        bad_blk = session.act("pilot:B", {"a": "block", "blk": {"missing-blk": attacker.ref}})
        self.assertFalse(bad_blk.ok)
        state = session.state
        self.assertEqual(before_blk, authoritative_state_hash(state))
        self.assertFalse(state.combat.blockers_declared)

        ok_blk = session.act("pilot:B", {"a": "block", "blk": {blocker.ref: attacker.ref}})
        self.assertTrue(ok_blk.ok, ok_blk.summary)
        state = session.state
        self.assertEqual([], list(state.stack))
        self.assertEqual([blocker.object_id], list(state.combat.blockers.get(attacker.object_id, [])))
        self.assertEqual("A", state.priority_player)
        self._assert_replay_ok(session, "rw703-4i-4j-replay", min_commands=4)


if __name__ == "__main__":
    unittest.main()
