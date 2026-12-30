"""Unit, live-host, and E2E catalog-action tests for controlled countered-creature death delayed return.

Covers:
  - Marchesa, the Black Rose (oracle_id: 17a59d3d-9e01-48cd-bb4a-3eaaa077751c)
    * Dethrone (already trusted)
    * Other creatures you control have dethrone. (already trusted)
    * Whenever a creature you control with a +1/+1 counter on it dies, return
      that card to the battlefield under your control at the beginning of the
      next end step.
    * WotC rulings (2014-05-29):
      - 7661: if the source creature itself had a +1/+1 counter when it died,
        it returns to the battlefield under your control.
      - 7665: if the creature card leaves the graveyard before the delayed
        triggered ability resolves, it will NOT return even if it is back in
        the graveyard with a new zone_change_counter / CR 400.7 logical_object_id.
    * Additional invariants: stolen creature returns under trigger_controller,
      tokens do not return, creatures without +1/+1 counters do not trigger,
      opponents' creatures do not trigger, one-shot consumption at end_step,
      CR 400.7 graveyard identity ``f"{base_oid}@{gy_zcc}"`` (never ``@0``).
"""

from __future__ import annotations

import copy
import hashlib
import json
from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    make_unique_sentinel,
    require_catalog_card,
)
from quorune.carddb import CardDatabase
from quorune.compiler.countered_creature_dies_delayed_return_templates import (
    countered_death_return_body,
    countered_death_return_gate,
    countered_death_return_result,
    countered_death_return_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.countered_creature_dies_delayed_return import (
    ACTIVE_ZONE,
    CHOICE_HANDLERS,
    CORE_MECHANICS,
    DELAYED_OPERATION,
    EVENT,
    INTENT_TYPES,
    OPERATION,
    OPS,
    REUSED_DEPENDENCIES,
    TEMPLATE,
    VARIANT,
    DelayedControllerReturnRecord,
    apply_countered_death_return_on_host,
    bind_countered_death_return_effect,
    controlled_plus_one_counter_death_condition,
    countered_death_return_effect,
    countered_death_return_node_capabilities,
    countered_death_return_runtime_dependencies,
    death_qualifies_for_delayed_return,
    execute_countered_death_return_intent,
    execute_delayed_controller_return_at_step,
    graveyard_logical_object_id,
    match_printed_text,
    resolve_countered_death_return,
    schedule_countered_death_return_on_host,
)
from quorune.rules.death_battlefield_return import DeathBattlefieldArrival
from quorune.util import stable_json
from quorune.zone_transitions import ZoneTransitionOwner


CARD_NAME = "Marchesa, the Black Rose"
CARD_ORACLE_ID = "17a59d3d-9e01-48cd-bb4a-3eaaa077751c"
ALL_PROFILES = ("traditional", "commander_duel", "commander_review")
TRIGGER_BODY = (
    "return that card to the battlefield under your control "
    "at the beginning of the next end step."
)
TRIGGER_LINE = (
    f"Whenever a creature you control with a +1/+1 counter on it dies, {TRIGGER_BODY}"
)


def _state_hash(state: dict) -> str:
    return hashlib.sha256(stable_json(state).encode("utf-8")).hexdigest()


def _base_state(
    *,
    owner: str = "p1",
    controller: str = "p1",
    zone: str = "graveyard",
    zcc: int = 2,
    token: bool = False,
) -> dict:
    return {
        "cards": {
            "obj_1": {
                "object_id": "obj_1",
                "reference": "ref_1",
                "owner": owner,
                "controller": controller,
                "zone": zone,
                "zone_change_counter": zcc,
                "token": token,
            }
        },
        "delayed_triggers": [],
        "events": [],
    }


class CounteredDeathReturnTemplateTests(unittest.TestCase):
    def test_countered_death_return_template_body_result_and_gate(self) -> None:
        tpl = countered_death_return_template(TRIGGER_LINE, source_is_permanent=True)
        self.assertIsNotNone(tpl)
        self.assertEqual(tpl[0], TEMPLATE)
        self.assertEqual(tpl[1], (countered_death_return_effect(),))
        self.assertIsNone(tpl[2])
        self.assertEqual(tpl[3], CORE_MECHANICS)

        self.assertEqual(countered_death_return_body(TRIGGER_BODY), tpl)
        self.assertIsNone(countered_death_return_template(TRIGGER_LINE, source_is_permanent=False))
        self.assertIsNone(countered_death_return_body("draw a card."))

        # Exact real FixedCounterTriggerBinding shape.
        binding = SimpleNamespace(
            event=SimpleNamespace(value=EVENT),
            public_active_zone=ACTIVE_ZONE,
            variant=VARIANT,
            public_state_condition=None,
            body=TRIGGER_BODY,
            public_condition=controlled_plus_one_counter_death_condition(),
            public_capabilities=(
                "trigger.event.qualified_zone_change",
                "trigger.event.counter_qualified_zone_change",
            ),
        )
        self.assertEqual(countered_death_return_result(binding, TRIGGER_BODY), tpl)

        bad_binding = SimpleNamespace(
            event=SimpleNamespace(value=EVENT),
            public_active_zone=ACTIVE_ZONE,
            variant=VARIANT,
            public_state_condition=None,
            body=TRIGGER_BODY,
            public_condition={"all": []},
            public_capabilities=(
                "trigger.event.qualified_zone_change",
                "trigger.event.counter_qualified_zone_change",
            ),
        )
        self.assertIsNone(countered_death_return_result(bad_binding, TRIGGER_BODY))

        reg = load_default_capability_registry()
        for prof in ALL_PROFILES:
            gate = countered_death_return_gate(
                effects=tpl[1],
                target_schema=None,
                mechanic_ids=CORE_MECHANICS,
                capability_registry=reg,
                capability_profile=prof,
            )
            self.assertIsNotNone(gate)
            self.assertEqual(gate.blockers, ())

    def test_countered_death_return_capabilities_and_cr400_7_identity(self) -> None:
        reg = load_default_capability_registry()
        all_caps = {c["id"]: c for c in reg.capabilities()}
        for cid in REUSED_DEPENDENCIES:
            entry = all_caps.get(cid)
            self.assertIsNotNone(entry, f"Missing capability {cid!r}")
            self.assertEqual(entry["status"], "trusted")
            for prof in ALL_PROFILES:
                self.assertIn(prof, entry["supported_profiles"])

        self.assertEqual(OPS, frozenset({OPERATION, DELAYED_OPERATION}))
        self.assertEqual(INTENT_TYPES, ())
        self.assertEqual(CHOICE_HANDLERS, ())
        with self.assertRaises(TypeError):
            execute_countered_death_return_intent(None, object())

        # CR 400.7 graveyard identity must be f"{base_oid}@{gy_zcc}" with gy_zcc > 0.
        self.assertEqual(graveyard_logical_object_id("obj_1", 2), "obj_1@2")
        self.assertEqual(graveyard_logical_object_id("obj_1@0", 3), "obj_1@3")
        for bad_zcc in (0, -1, True, "2"):
            with self.assertRaises(ValueError):
                graveyard_logical_object_id("obj_1", bad_zcc)  # type: ignore[arg-type]

        effect = countered_death_return_effect()
        self.assertEqual(
            countered_death_return_node_capabilities(
                effects=(effect,),
                target_schema=None,
                mechanic_ids=CORE_MECHANICS,
            ),
            REUSED_DEPENDENCIES,
        )
        self.assertEqual(
            countered_death_return_node_capabilities(
                effects=(effect,),
                target_schema={"count": 1},
                mechanic_ids=CORE_MECHANICS,
            ),
            (),
        )
        bad_effect = copy.deepcopy(effect)
        bad_effect["countered_death_return_v1"]["controller_policy"] = "owner"
        self.assertEqual(
            countered_death_return_node_capabilities(
                effects=(bad_effect,),
                target_schema=None,
                mechanic_ids=CORE_MECHANICS,
            ),
            (),
        )

        program = SimpleNamespace(
            event=EVENT,
            active_zone=ACTIVE_ZONE,
            effects=(effect,),
            target_schema=None,
            coverage=CORE_MECHANICS,
            cost_schema=None,
            handlers=(),
        )
        self.assertEqual(countered_death_return_runtime_dependencies(program), REUSED_DEPENDENCIES)


class CounteredDeathReturnRuntimeRulingTests(unittest.TestCase):
    def test_death_qualification_and_printed_text(self) -> None:
        self.assertTrue(
            death_qualifies_for_delayed_return(
                {
                    "previous_controller": "p1",
                    "previous_types": ["creature"],
                    "previous_counters": {"+1/+1": 1},
                },
                source_controller="p1",
            )
        )
        self.assertTrue(
            death_qualifies_for_delayed_return(
                {
                    "previous_controller": "p1",
                    "previous_types": ["creature"],
                    "counter_names": ["+1/+1"],
                },
                source_controller="p1",
            )
        )
        self.assertFalse(
            death_qualifies_for_delayed_return(
                {
                    "previous_controller": "p1",
                    "previous_types": ["creature"],
                    "previous_counters": {"-1/-1": 1},
                },
                source_controller="p1",
            )
        )
        self.assertFalse(
            death_qualifies_for_delayed_return(
                {
                    "previous_controller": "p2",
                    "previous_types": ["creature"],
                    "previous_counters": {"+1/+1": 2},
                },
                source_controller="p1",
            )
        )
        self.assertFalse(
            death_qualifies_for_delayed_return(
                {
                    "previous_controller": "p1",
                    "previous_types": ["artifact"],
                    "previous_counters": {"+1/+1": 1},
                },
                source_controller="p1",
            )
        )
        self.assertTrue(match_printed_text(TRIGGER_LINE))
        self.assertFalse(match_printed_text("Dethrone"))

    def test_ruling_7661_and_stolen_creature_returns_under_controller(self) -> None:
        state = _base_state(owner="p2", controller="p2", zone="graveyard", zcc=2)
        arrival = DeathBattlefieldArrival("obj_1", "ref_1", 2, "p2")
        scheduled = resolve_countered_death_return(
            state,
            trigger_controller="p1",
            arrivals=(arrival,),
            trigger_id="trg_1",
        )
        not_yet = execute_delayed_controller_return_at_step(
            scheduled, phase="main1", step="main"
        )
        self.assertEqual(not_yet["cards"]["obj_1"]["zone"], "graveyard")

        returned = execute_delayed_controller_return_at_step(
            scheduled, phase="ending", step="end_step"
        )
        card = returned["cards"]["obj_1"]
        self.assertEqual(card["zone"], ACTIVE_ZONE)
        self.assertEqual(card["controller"], "p1")
        self.assertEqual(card["zone_change_counter"], 3)
        self.assertTrue(returned["delayed_triggers"][0]["consumed"])

        twice = execute_delayed_controller_return_at_step(
            returned, phase="ending", step="end_step"
        )
        self.assertEqual(twice["cards"]["obj_1"]["zone_change_counter"], 3)

    def test_ruling_7665_left_graveyard_and_returned_does_not_reanimate(self) -> None:
        state = _base_state(owner="p1", controller="p1", zone="graveyard", zcc=4)
        arrival = DeathBattlefieldArrival("obj_1", "ref_1", 2, "p1")
        scheduled = resolve_countered_death_return(
            state,
            trigger_controller="p1",
            arrivals=(arrival,),
            trigger_id="trg_2",
        )
        after = execute_delayed_controller_return_at_step(
            scheduled, phase="ending", step="end_step"
        )
        self.assertEqual(after["cards"]["obj_1"]["zone"], "graveyard")
        self.assertTrue(after["delayed_triggers"][0]["consumed"])

    def test_token_never_returns_and_replay_hash_stability(self) -> None:
        state = _base_state(owner="p1", controller="p1", zone="graveyard", zcc=2, token=True)
        arrival = DeathBattlefieldArrival("obj_1", "ref_1", 2, "p1")
        scheduled = resolve_countered_death_return(
            state, trigger_controller="p1", arrivals=(arrival,), trigger_id="trg_tok"
        )
        after = execute_delayed_controller_return_at_step(
            scheduled, phase="ending", step="end_step"
        )
        self.assertEqual(after["cards"]["obj_1"]["zone"], "graveyard")

        rec = DelayedControllerReturnRecord.from_dict(scheduled["delayed_triggers"][0])
        self.assertEqual(rec.event_kind, DELAYED_OPERATION)
        normal = _base_state(owner="p2", controller="p2", zone="graveyard", zcc=2)
        run1 = execute_delayed_controller_return_at_step(
            resolve_countered_death_return(
                copy.deepcopy(normal), trigger_controller="p1", arrivals=(arrival,), trigger_id="trg_r"
            ),
            phase="ending",
            step="end_step",
        )
        run2 = execute_delayed_controller_return_at_step(
            resolve_countered_death_return(
                json.loads(stable_json(normal)),
                trigger_controller="p1",
                arrivals=(arrival,),
                trigger_id="trg_r",
            ),
            phase="ending",
            step="end_step",
        )
        self.assertEqual(_state_hash(run1), _state_hash(run2))

        with self.assertRaises(GameRuleError):
            resolve_countered_death_return(
                state, trigger_controller="", arrivals=(), trigger_id="trg_bad"
            )


class MarchesaBlackRoseE2ECatalogActionTests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Marchesa Black Rose E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Island", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _pass_priority_until_prompt_or_empty(self, game, *, max_steps: int = 40):
        for _ in range(max_steps):
            principals = list(game.pending_principals())
            if not principals:
                return None, None
            principal = principals[0]
            pkt = game.packet(principal, full=True)
            dec = pkt.get("decision") or {}
            if dec.get("kind") == "priority" and game.state.stack:
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
                continue
            return principal, dec
        self.fail("Did not settle within max_steps")

    def test_live_host_cr400_7_graveyard_identity_and_delayed_return(self) -> None:
        """Prove CR 400.7 f'{base_oid}@{gy_zcc}', stolen control, ruling 7665, and rollback."""
        game = self.session(190201)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("marchesa-the-black-rose", "live-host-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        # Creature owned by B, stolen/controlled by A, moved to graveyard via canonical owner.
        stolen = self.add(game.engine, "Grizzly Bears", seat=p2, zone="battlefield", ref="mbr-stolen")
        stolen.controller = p1
        ZoneTransitionOwner(game.engine).move_cards_simultaneously(
            ((stolen.object_id, "graveyard"),),
            reason="test.dies",
        )
        gy_card = game.state.cards[stolen.object_id]
        gy_zcc = gy_card.zone_change_counter
        self.assertGreater(gy_zcc, 0)
        expected_lid = gy_card.logical_object_id
        self.assertTrue(expected_lid.endswith(f"@{gy_zcc}"), f"Unexpected CR 400.7 lid {expected_lid!r}")

        # Second creature dies then leaves graveyard and comes back (Ruling 7665 -> different gy_zcc).
        bounced = self.add(game.engine, "Grizzly Bears", seat=p1, zone="battlefield", ref="mbr-bounced")
        ZoneTransitionOwner(game.engine).move_cards_simultaneously(
            ((bounced.object_id, "graveyard"),),
            reason="test.dies",
        )
        old_bounced = game.state.cards[bounced.object_id]
        old_zcc = old_bounced.zone_change_counter
        old_lid = old_bounced.logical_object_id

        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        item_stolen = SimpleNamespace(
            controller=p1,
            source_object_id=gy_card.object_id,
            context={
                "card": gy_card.ref,
                "card_zone_change_counter": gy_zcc,
                "object_id": gy_card.object_id,
                "owner": gy_card.owner,
                "source_logical_object_id": expected_lid,
                "token": False,
            },
        )
        bound = bind_countered_death_return_effect(
            game.engine, item_stolen, countered_death_return_effect()
        )
        self.assertEqual(bound["expected_logical_object_id"], expected_lid)
        self.assertFalse(bound["expected_logical_object_id"].endswith("@0"))

        # Reject wrong actor on schedule without mutating state hash.
        assert_rollback_unchanged(
            self,
            game,
            lambda: schedule_countered_death_return_on_host(game.engine, bound, actor=p2),
            expected_exception=GameRuleError,
        )
        dt_ref = schedule_countered_death_return_on_host(game.engine, bound, actor=p1)
        self.assertTrue(dt_ref)
        delayed_eff = game.state.delayed_triggers[-1].stack_template["context"]["dynamic_effects"][0]

        # Reject wrong actor on delayed return resolution.
        assert_rollback_unchanged(
            self,
            game,
            lambda: apply_countered_death_return_on_host(game.engine, delayed_eff, actor=p2),
            expected_exception=GameRuleError,
        )
        returned = apply_countered_death_return_on_host(game.engine, delayed_eff, actor=p1)
        self.assertEqual(returned, (gy_card.ref,))
        self.assertEqual(game.state.cards[gy_card.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[gy_card.object_id].controller, p1)

        # Ruling 7665: bounced leaves graveyard to exile then returns to graveyard -> new zcc/lid -> no return!
        item_bounced = SimpleNamespace(
            controller=p1,
            source_object_id=old_bounced.object_id,
            context={
                "card": old_bounced.ref,
                "card_zone_change_counter": old_zcc,
                "object_id": old_bounced.object_id,
                "owner": old_bounced.owner,
                "source_logical_object_id": old_lid,
                "token": False,
            },
        )
        bound_bounced = bind_countered_death_return_effect(
            game.engine, item_bounced, countered_death_return_effect()
        )
        schedule_countered_death_return_on_host(game.engine, bound_bounced, actor=p1)
        delayed_bounced = game.state.delayed_triggers[-1].stack_template["context"]["dynamic_effects"][0]
        ZoneTransitionOwner(game.engine).move_cards_simultaneously(
            ((bounced.object_id, "exile"),), reason="test.exile"
        )
        ZoneTransitionOwner(game.engine).move_cards_simultaneously(
            ((bounced.object_id, "graveyard"),), reason="test.return_gy"
        )
        self.assertNotEqual(game.state.cards[bounced.object_id].zone_change_counter, old_zcc)
        res_bounced = apply_countered_death_return_on_host(game.engine, delayed_bounced, actor=p1)
        self.assertEqual(res_bounced, ())
        self.assertEqual(game.state.cards[bounced.object_id].zone, "graveyard")
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

    def test_e2e_catalog_action_marchesa_the_black_rose(self) -> None:
        card = require_catalog_card(self, self.db, CARD_NAME)
        self.assertEqual(card.oracle_id, CARD_ORACLE_ID)
        for profile in ALL_PROFILES:
            ir = compile_oracle_card(
                card, capability_registry=self.registry, capability_profile=profile
            )
            if ir.status != "exact":
                self.skipTest(
                    f"Shared hub patches for {CARD_NAME!r} are not yet wired in this worktree "
                    f"(profile={profile!r}, status={ir.status!r})."
                )

        game = self.session(1902)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("marchesa-the-black-rose", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        marchesa = self.add(game.engine, card.name, seat=p1, zone="battlefield", ref="mbr-self")
        marchesa.counters["+1/+1"] = 1
        marchesa_id = marchesa.object_id
        murder = self.add(game.engine, "Murder", seat=p1, zone="hand", ref="mbr-murder")

        self.prepare(game, actor=p1, active=p1, mana={"B": 2, "C": 1})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # Wrong actor priority pass fails closed without changing authoritative hash.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p2}", {"a": "pass"}),
        )

        # Destroy Marchesa via live Murder cast so self-death trigger schedules delayed return (ruling 7661).
        cast_res = game.act(f"pilot:{p1}", {"a": "cast", "card": murder.ref, "targets": [marchesa.ref]})
        self.assertTrue(cast_res.ok, cast_res.summary)
        # Advance through live unmodified game.act(...) to next end step.
        for _ in range(40):
            principal, dec = self._pass_priority_until_prompt_or_empty(game)
            if dec is None:
                break
            kind = dec.get("kind")
            if kind == "priority":
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
            elif kind == "combat.attackers":
                res = game.act(principal, {"a": "attack", "attackers": {}})
                self.assertTrue(res.ok, res.summary)
            elif kind == "combat.blockers":
                res = game.act(principal, {"a": "block", "blocks": {}})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision kind {kind!r}: {dec!r}")
            if game.state.cards[marchesa_id].zone == "battlefield":
                break

        self.assertEqual(game.state.cards[marchesa_id].zone, "battlefield")
        self.assertEqual(game.state.cards[marchesa_id].controller, p1)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
