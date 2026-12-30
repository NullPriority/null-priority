"""Unit, live-host, and E2E catalog-action tests for flying-attacker optional Dragon transform.

Covers:
  - Shadow Puppeteers (oracle_id: 0a570fdb-2104-4592-b158-5b5d88f1d087)
    * Flying, ward {2} (already trusted)
    * When this creature enters, create two 1/1 black Faerie Rogue creature tokens
      with flying. (already trusted)
    * Whenever a creature you control with flying attacks, you may have it become
      a red Dragon with base power and toughness 4/4 in addition to its other
      colors and types until end of turn.
    * WotC rulings (2023-09-01):
      - 3311: losing flying before resolution still transforms without granting flying.
      - 3312: ceasing to be a creature before resolution only adds red color.
      - 3313: Layer 7b timestamp ordering (overwrites earlier, overwritten by later).
      - 3314: does not remove any abilities.
      - 3315: Layer 7c modifiers (+1/+1 counters, pumps) apply on top regardless of timestamp.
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
from quorune.compiler.flying_attack_dragon_transform_templates import (
    flying_attack_dragon_body,
    flying_attack_dragon_gate,
    flying_attack_dragon_result,
    flying_attack_dragon_template,
)
from quorune.continuous_effect_state import (
    ContinuousEffectDuration,
    ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from quorune.continuous_effects import ContinuousOperation, Layer
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.flying_attack_dragon_transform import (
    ACTIVE_ZONE,
    BOUND_DECISION_FIELD,
    CHOICE_FIELD,
    CHOICE_HANDLERS,
    CORE_MECHANICS,
    DECISION_ACCEPT,
    DECISION_DECLINE,
    EVENT,
    INTENT_TYPES,
    OPERATION,
    OPS,
    REUSED_DEPENDENCIES,
    STATE_ANNOTATION,
    TEMPLATE,
    VARIANT,
    FlyingAttackDragonTransformChoiceHandler,
    apply_flying_attack_dragon_transform_on_host,
    attacker_qualifies,
    bind_flying_attack_dragon_effect,
    controlled_flying_attacker_condition,
    evaluate_transformed_characteristics,
    execute_flying_attack_dragon_intent,
    expire_flying_attack_dragon_modifiers,
    flying_attack_dragon_effect,
    flying_attack_dragon_node_capabilities,
    flying_attack_dragon_runtime_dependencies,
    match_printed_text,
    resolve_flying_attack_dragon_transform,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.util import stable_json


CARD_NAME = "Shadow Puppeteers"
CARD_ORACLE_ID = "0a570fdb-2104-4592-b158-5b5d88f1d087"
ALL_PROFILES = ("traditional", "commander_duel", "commander_review")
TRIGGER_BODY = (
    "you may have it become a red Dragon with base power and toughness 4/4 "
    "in addition to its other colors and types until end of turn."
)
TRIGGER_LINE = f"Whenever a creature you control with flying attacks, {TRIGGER_BODY}"


def _state_hash(state: dict) -> str:
    return hashlib.sha256(stable_json(state).encode("utf-8")).hexdigest()


def _base_state(
    *,
    types: list[str] | None = None,
    keywords: list[str] | None = None,
    colors: list[str] | None = None,
    subtypes: list[str] | None = None,
    base_power: int = 1,
    base_toughness: int = 1,
    counters: dict[str, int] | None = None,
    power_delta: int = 0,
    toughness_delta: int = 0,
) -> dict:
    return {
        "cards": {
            "atk_1": {
                "object_id": "atk_1",
                "controller": "p1",
                "zone": "battlefield",
                "zone_change_counter": 1,
                "types": list(types if types is not None else ["creature"]),
                "keywords": list(keywords if keywords is not None else ["flying"]),
                "colors": list(colors if colors is not None else ["B"]),
                "subtypes": list(subtypes if subtypes is not None else ["Faerie", "Rogue"]),
                "base_power": base_power,
                "base_toughness": base_toughness,
                "base_pt_timestamp": 1,
                "counters": dict(counters or {}),
                "power_delta": power_delta,
                "toughness_delta": toughness_delta,
                "later_base_pt_effects": [],
            }
        },
        "next_timestamp": 10,
        STATE_ANNOTATION: [],
        "events": [],
    }


class FlyingAttackDragonTemplateTests(unittest.TestCase):
    def test_flying_attack_dragon_template_body_result_and_gate(self) -> None:
        tpl = flying_attack_dragon_template(TRIGGER_LINE, source_is_permanent=True)
        self.assertIsNotNone(tpl)
        self.assertEqual(tpl[0], TEMPLATE)
        self.assertEqual(tpl[1], (flying_attack_dragon_effect(),))
        self.assertIsNone(tpl[2])
        self.assertEqual(tpl[3], CORE_MECHANICS)

        self.assertEqual(flying_attack_dragon_body(TRIGGER_BODY), tpl)
        self.assertIsNone(flying_attack_dragon_template(TRIGGER_LINE, source_is_permanent=False))
        self.assertIsNone(flying_attack_dragon_body("draw a card."))

        # Exact real FixedCounterTriggerBinding shape.
        binding = SimpleNamespace(
            event=SimpleNamespace(value=EVENT),
            public_active_zone=ACTIVE_ZONE,
            variant=VARIANT,
            public_state_condition=None,
            body=TRIGGER_BODY,
            public_condition=controlled_flying_attacker_condition(),
            public_capabilities=("trigger.event.qualified_attack_singular",),
        )
        self.assertEqual(flying_attack_dragon_result(binding, TRIGGER_BODY), tpl)

        bad_binding = SimpleNamespace(
            event=SimpleNamespace(value=EVENT),
            public_active_zone=ACTIVE_ZONE,
            variant=VARIANT,
            public_state_condition=None,
            body=TRIGGER_BODY,
            public_condition={"all": []},
            public_capabilities=("trigger.event.qualified_attack_singular",),
        )
        self.assertIsNone(flying_attack_dragon_result(bad_binding, TRIGGER_BODY))

        reg = load_default_capability_registry()
        for prof in ALL_PROFILES:
            gate = flying_attack_dragon_gate(
                effects=tpl[1],
                target_schema=None,
                mechanic_ids=CORE_MECHANICS,
                capability_registry=reg,
                capability_profile=prof,
            )
            self.assertIsNotNone(gate)
            self.assertEqual(gate.blockers, ())

    def test_flying_attack_dragon_capabilities_and_dispatch_exports(self) -> None:
        reg = load_default_capability_registry()
        all_caps = {c["id"]: c for c in reg.capabilities()}
        for cid in REUSED_DEPENDENCIES:
            entry = all_caps.get(cid)
            self.assertIsNotNone(entry, f"Missing capability {cid!r}")
            self.assertEqual(entry["status"], "trusted")
            for prof in ALL_PROFILES:
                self.assertIn(prof, entry["supported_profiles"])

        self.assertEqual(OPS, frozenset({OPERATION}))
        self.assertEqual(INTENT_TYPES, ())
        self.assertEqual(len(CHOICE_HANDLERS), 1)
        handler = CHOICE_HANDLERS[0]
        self.assertIsInstance(handler, FlyingAttackDragonTransformChoiceHandler)
        self.assertFalse(handler.requires_round_responder)
        with self.assertRaises(TypeError):
            execute_flying_attack_dragon_intent(None, object())

        effect = flying_attack_dragon_effect()
        self.assertEqual(
            flying_attack_dragon_node_capabilities(
                effects=(effect,),
                target_schema=None,
                mechanic_ids=CORE_MECHANICS,
            ),
            REUSED_DEPENDENCIES,
        )
        self.assertEqual(
            flying_attack_dragon_node_capabilities(
                effects=(effect,),
                target_schema={"count": 1},
                mechanic_ids=CORE_MECHANICS,
            ),
            (),
        )
        self.assertEqual(
            flying_attack_dragon_node_capabilities(
                effects=({**effect, "optional": False},),
                target_schema=None,
                mechanic_ids=CORE_MECHANICS,
            ),
            (),
        )
        self.assertEqual(
            flying_attack_dragon_node_capabilities(
                effects=({**effect, "extra": 1},),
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
        self.assertEqual(flying_attack_dragon_runtime_dependencies(program), REUSED_DEPENDENCIES)


class FlyingAttackDragonRuntimeRulingTests(unittest.TestCase):
    def test_attacker_qualification_and_printed_text(self) -> None:
        state = _base_state()
        self.assertTrue(attacker_qualifies(state["cards"]["atk_1"], source_controller="p1"))
        self.assertFalse(attacker_qualifies(state["cards"]["atk_1"], source_controller="p2"))
        no_fly = _base_state(keywords=[])["cards"]["atk_1"]
        self.assertFalse(attacker_qualifies(no_fly, source_controller="p1"))
        self.assertTrue(match_printed_text(TRIGGER_LINE))
        self.assertFalse(match_printed_text("Flying"))

    def test_accept_adds_red_dragon_4_4_preserves_abilities_and_expires(self) -> None:
        state = _base_state(
            colors=["B"],
            subtypes=["Faerie", "Rogue"],
            keywords=["flying", "deathtouch"],
            base_power=1,
            base_toughness=1,
            counters={"+1/+1": 1},
            power_delta=2,
            toughness_delta=0,
        )
        after = resolve_flying_attack_dragon_transform(
            state,
            attacker_id="atk_1",
            zone_change_counter=1,
            controller="p1",
            accept=True,
        )
        eff = evaluate_transformed_characteristics(after, object_id="atk_1")
        self.assertEqual(eff["colors"], ("B", "R"))
        self.assertEqual(eff["subtypes"], ("Faerie", "Rogue", "Dragon"))
        self.assertEqual(eff["keywords"], ("flying", "deathtouch"))
        self.assertEqual(eff["base_power"], 4)
        self.assertEqual(eff["base_toughness"], 4)
        self.assertEqual(eff["power"], 7)
        self.assertEqual(eff["toughness"], 5)

        cleaned = expire_flying_attack_dragon_modifiers(after, step="cleanup")
        eff_after = evaluate_transformed_characteristics(cleaned, object_id="atk_1")
        self.assertEqual(eff_after["colors"], ("B",))
        self.assertEqual(eff_after["subtypes"], ("Faerie", "Rogue"))
        self.assertEqual(eff_after["base_power"], 1)
        self.assertEqual(eff_after["base_toughness"], 1)

    def test_decline_leaves_state_unchanged_and_bad_accept_fails(self) -> None:
        state = _base_state()
        before = _state_hash(state)
        after = resolve_flying_attack_dragon_transform(
            state,
            attacker_id="atk_1",
            zone_change_counter=1,
            controller="p1",
            accept=False,
        )
        self.assertEqual(_state_hash(after), before)
        with self.assertRaises(GameRuleError):
            resolve_flying_attack_dragon_transform(
                state,
                attacker_id="atk_1",
                zone_change_counter=1,
                controller="p1",
                accept="yes",  # type: ignore[arg-type]
            )

    def test_ruling_3311_losing_flying_before_resolution(self) -> None:
        state = _base_state(keywords=["flying"])
        state["cards"]["atk_1"]["keywords"] = []
        after = resolve_flying_attack_dragon_transform(
            state, attacker_id="atk_1", zone_change_counter=1, controller="p1", accept=True
        )
        eff = evaluate_transformed_characteristics(after, object_id="atk_1")
        self.assertIn("R", eff["colors"])
        self.assertIn("Dragon", eff["subtypes"])
        self.assertEqual((eff["base_power"], eff["base_toughness"]), (4, 4))
        self.assertNotIn("flying", eff["keywords"])

    def test_ruling_3312_stops_being_creature_before_resolution(self) -> None:
        state = _base_state(types=["enchantment"], subtypes=["Saga"], colors=["U"])
        after = resolve_flying_attack_dragon_transform(
            state, attacker_id="atk_1", zone_change_counter=1, controller="p1", accept=True
        )
        eff = evaluate_transformed_characteristics(after, object_id="atk_1")
        self.assertFalse(eff["is_creature"])
        self.assertEqual(eff["colors"], ("U", "R"))
        self.assertEqual(eff["subtypes"], ("Saga",))
        self.assertNotIn("base_power", eff)

    def test_ruling_3313_layer_7b_timestamp_ordering(self) -> None:
        state = _base_state(base_power=2, base_toughness=2)
        after = resolve_flying_attack_dragon_transform(
            state, attacker_id="atk_1", zone_change_counter=1, controller="p1", accept=True
        )
        eff_mid = evaluate_transformed_characteristics(after, object_id="atk_1")
        self.assertEqual((eff_mid["base_power"], eff_mid["base_toughness"]), (4, 4))

        after["cards"]["atk_1"]["later_base_pt_effects"].append(
            {"timestamp": 99, "power": 1, "toughness": 1}
        )
        eff_late = evaluate_transformed_characteristics(after, object_id="atk_1")
        self.assertEqual((eff_late["base_power"], eff_late["base_toughness"]), (1, 1))

    def test_stale_zone_change_counter_and_replay_hash_stability(self) -> None:
        state = _base_state()
        stale = resolve_flying_attack_dragon_transform(
            state, attacker_id="atk_1", zone_change_counter=99, controller="p1", accept=True
        )
        self.assertEqual(stale[STATE_ANNOTATION], [])

        run1 = resolve_flying_attack_dragon_transform(
            copy.deepcopy(state), attacker_id="atk_1", zone_change_counter=1, controller="p1", accept=True
        )
        run2 = resolve_flying_attack_dragon_transform(
            json.loads(stable_json(state)),
            attacker_id="atk_1",
            zone_change_counter=1,
            controller="p1",
            accept=True,
        )
        self.assertEqual(_state_hash(run1), _state_hash(run2))


class ShadowPuppeteersE2ECatalogActionTests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Shadow Puppeteers E2E",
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

    def test_live_host_choice_handler_and_canonical_layers_rulings(self) -> None:
        """Exercise real SemanticChoiceHandler + create_resolution_continuous_effect."""
        game = self.session(190101)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("shadow-puppeteers", "live-host-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel
        flyer = self.add(game.engine, "Storm Crow", seat=p1, zone="battlefield", ref="sp-flyer")
        flyer.counters["+1/+1"] = 1
        source = self.add(game.engine, "Isamaru, Hound of Konda", seat=p1, zone="battlefield", ref="sp-src")
        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        item = SimpleNamespace(
            controller=p1,
            ref="ST:sp-1",
            source_object_id=source.object_id,
            context={
                "attacker": flyer.ref,
                "attacker_object_id": flyer.object_id,
                "attacker_logical_object_id": flyer.logical_object_id,
                "controller": p1,
                "source_object_id": source.object_id,
                "source_logical_object_id": source.logical_object_id,
                "source_ref": source.ref,
            },
        )
        bound = bind_flying_attack_dragon_effect(game.engine, item, flying_attack_dragon_effect())
        self.assertIsNotNone(bound)

        handler = FlyingAttackDragonTransformChoiceHandler()
        ctx = SimpleNamespace(stack_controller=p1, actor=p2, reason="test.sp", stack_ref=item.ref)
        prep = handler.prepare_with_host(game.engine, bound, ctx)
        self.assertIsNotNone(prep.continuation_effect)

        # Reject invalid decision and wrapped continuation.effect unwrap.
        query = SimpleNamespace(host=game.engine, active_seats=(p1, p2))
        wrapped = SimpleNamespace(effect=prep.continuation_effect)
        with self.assertRaises(SemanticChoiceError):
            handler.complete_with_host(game.engine, wrapped, {CHOICE_FIELD: "maybe"}, query)

        # Decline path leaves authoritative hash untouched.
        before = authoritative_state_hash(game.state)
        decline_comp = handler.complete_with_host(
            game.engine,
            wrapped,
            {"action_id": "choose", "action": "choose", "choice_schema": {}, CHOICE_FIELD: DECISION_DECLINE},
            query,
        )
        decline_res = apply_flying_attack_dragon_transform_on_host(
            game.engine, decline_comp.intents[0].effect, actor=p1
        )
        self.assertFalse(decline_res["applied"])
        self.assertEqual(authoritative_state_hash(game.state), before)

        # Reject wrong actor cleanly without state mutation.
        accept_comp = handler.complete_with_host(
            game.engine,
            wrapped,
            {"action_id": "choose", "action": "choose", "choice_schema": {}, CHOICE_FIELD: DECISION_ACCEPT},
            query,
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: apply_flying_attack_dragon_transform_on_host(
                game.engine, accept_comp.intents[0].effect, actor=p2
            ),
            expected_exception=GameRuleError,
        )

        # Ruling 3315: pre-existing Layer 7c +1/+1 pump applies on top regardless of timestamp.
        create_resolution_continuous_effect(
            game.engine,
            source=ResolutionEffectSource(
                object_id=source.object_id,
                logical_object_id=source.logical_object_id,
                card_ref=source.ref,
                stack_ref="ST:sp-early-pump",
            ),
            targets=(flyer,),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            operations=(ContinuousOperation("modify_power_toughness", [1, 1]),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )

        # Accept applies canonical Layer 4/5/7b; Storm Crow (1/2 U Bird + Layer 7c +1/+1) -> 5/5 U/R Bird Dragon with flying!
        out = apply_flying_attack_dragon_transform_on_host(
            game.engine, accept_comp.intents[0].effect, actor=p1
        )
        self.assertTrue(out["applied"])
        snap = game.engine._effective_card_data(flyer)
        self.assertIn("R", snap["colors"])
        self.assertIn("U", snap["colors"])
        self.assertIn("Dragon", snap["type_line"])
        self.assertIn("Bird", snap["type_line"])
        self.assertIn("flying", {k.casefold() for k in snap["keywords"]})
        self.assertEqual((int(snap["power"]), int(snap["toughness"])), (5, 5))

        # Ruling 3313: later Layer 7b base P/T overwrites 4/4 -> 1/1 (Layer 7c +1/+1 remains -> 2/2).
        create_resolution_continuous_effect(
            game.engine,
            source=ResolutionEffectSource(
                object_id=source.object_id,
                logical_object_id=source.logical_object_id,
                card_ref=source.ref,
                stack_ref="ST:sp-later",
            ),
            targets=(flyer,),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7b",
            operations=(ContinuousOperation("set_power_toughness", [1, 1]),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        snap_late = game.engine._effective_card_data(flyer)
        self.assertEqual((int(snap_late["power"]), int(snap_late["toughness"])), (2, 2))

        # Ruling 3312 (live host): noncreature permanent gains Red only — no Dragon subtype and no 4/4 P/T.
        enchantment = self.add(game.engine, "Pacifism", seat=p1, zone="battlefield", ref="sp-noncreature-ench")
        noncre_effect = {
            **dict(accept_comp.intents[0].effect),
            "attacker": enchantment.ref,
            "attacker_object_id": enchantment.object_id,
            "attacker_logical_object_id": enchantment.logical_object_id,
        }
        noncre_out = apply_flying_attack_dragon_transform_on_host(game.engine, noncre_effect, actor=p1)
        self.assertTrue(noncre_out["applied"])
        noncre_snap = game.engine._effective_card_data(game.state.cards[enchantment.object_id])
        self.assertIn("R", noncre_snap["colors"])
        self.assertNotIn("Dragon", noncre_snap["type_line"])
        self.assertIsNone(noncre_snap.get("power"))
        self.assertIsNone(noncre_snap.get("toughness"))
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

    def test_e2e_catalog_action_shadow_puppeteers(self) -> None:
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

        game = self.session(1901)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("shadow-puppeteers", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        puppet = self.add(game.engine, card.name, seat=p1, zone="battlefield", ref="sp-puppet")
        flyer = self.add(game.engine, "Storm Crow", seat=p1, zone="battlefield", ref="sp-crow")
        flyer_id = flyer.object_id

        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # Wrong actor priority pass fails closed without changing authoritative hash.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p2}", {"a": "pass"}),
        )

        # Advance through live unmodified game.act(...) to combat attackers and accept transform.
        for _ in range(30):
            principal, dec = self._pass_priority_until_prompt_or_empty(game)
            if dec is None:
                break
            kind = dec.get("kind")
            if kind == "priority":
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
            elif kind == "combat.attackers":
                res = game.act(principal, {"a": "attack", "attackers": {flyer.ref: p2}})
                self.assertTrue(res.ok, res.summary)
            elif kind == "combat.blockers":
                res = game.act(principal, {"a": "block", "blocks": {}})
                self.assertTrue(res.ok, res.summary)
            elif kind == "semantic.choice":
                res = game.act(principal, {"action_id": "choose", CHOICE_FIELD: DECISION_ACCEPT})
                self.assertTrue(res.ok, res.summary)
                break
            else:
                self.fail(f"Unexpected decision kind {kind!r}: {dec!r}")

        self._pass_priority_until_prompt_or_empty(game)
        snap = game.engine._effective_card_data(game.state.cards[flyer_id])
        self.assertIn("R", snap["colors"])
        self.assertIn("Dragon", snap["type_line"])
        self.assertEqual((int(snap["power"]), int(snap["toughness"])), (4, 4))
        self.assertIsNotNone(puppet.object_id)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
