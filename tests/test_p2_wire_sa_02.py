from __future__ import annotations
import scenario_protocol_fixture as scenario

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from capability_registry_support import registry_without_cap
# Inlined from declarative spec p2_wire_specs/sa_01_14.json
BORG_INCURSION_CAPABILITY = 'spell.tokens_and_artifact_creature_protection_choice'
CAPTAIN_KIRK_ANTHEM_CAPABILITY = 'static.anthem.spacecraft_creatures_plus_three'
CAPTAIN_KIRK_SEARCH_CAPABILITY = 'trigger.etb_or_attack.search_basic_land_or_named_card_to_hand'
CHIEF_MONTGOMERY_SCOTT_CAPABILITY = 'activation.hand_to_battlefield.creature_or_spacecraft_distinct_land_counters'
CHRONOMANTIC_ESCAPE_CAPABILITY = 'spell.prevent_attacks_until_next_turn_and_exile_with_time_counters'
CMDR_TROI_CAPABILITY = 'activation.target_active_opponent_free_hand_cast_copy_or_draw'
COLOSSAL_CLONE_MASTER_CAPABILITY = 'replacement.entry.copy_creature_nonlegendary_distinct_lands_pt'
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.p2_sa_02 import (
    PRODUCTION_CARDS,
    WIRED_CARDS,
    FAMILY_CARDS,
    STARSHIP_ENTERPRISE_NAME,
    can_attack_defender_with_chronomantic_escape,
    captain_kirk_spacecraft_bonus,
    compute_colossal_clone_copy,
    count_differently_named_lands,
    is_captain_kirk_searchable_card,
    resolve_captain_kirk_search,
    resolve_chief_montgomery_scott,
    resolve_chronomantic_escape,
    resolve_cmdr_troi,
)
from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.suspend import SUSPEND_UPKEEP_SEMANTIC_KEY
from native_database_fixture import native_database_teardown

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str], ...] = (
    (
        "Borg Incursion",
        BORG_INCURSION_CAPABILITY,
    ),
    (
        "Captain Kirk, Boldly Going",
        CAPTAIN_KIRK_ANTHEM_CAPABILITY,
    ),
    (
        "Captain Kirk, Boldly Going",
        CAPTAIN_KIRK_SEARCH_CAPABILITY,
    ),
    (
        "Chief Montgomery Scott",
        CHIEF_MONTGOMERY_SCOTT_CAPABILITY,
    ),
    (
        "Chronomantic Escape",
        CHRONOMANTIC_ESCAPE_CAPABILITY,
    ),
    (
        "Cmdr. Troi, Outgoing Empath",
        CMDR_TROI_CAPABILITY,
    ),
    (
        "Colossal Clone Master",
        COLOSSAL_CLONE_MASTER_CAPABILITY,
    ),
)


class ChronomanticEscapeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(_PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Escape", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 99),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_restriction_journal_preserves_legacy_scopes_and_rejects_conflicting_scope(self):
        from quorune.next_turn_attack_restriction_model import ResolvedNextTurnAttackRestriction as Restriction

        for version, turn, player_only in ((1, 2, False), (2, None, False), (3, None, True)):
            original = Restriction("CE1", "stack", 1, "B", "A", turn, player_only=player_only)
            raw = original.to_dict()
            self.assertEqual(version, raw["schema_version"])
            self.assertEqual(original, Restriction.from_dict(raw))
            with self.assertRaises(ValueError):
                Restriction.from_dict({**raw, "scope": "all"})
        with self.assertRaises(ValueError):
            Restriction("CE1", "stack", 1, "B", "A", 1, player_only=True)

    def _game(self, *, copy=False, suspend=False):
        game = self.session(621123 + copy + 2 * suspend)
        game.state.config.semantic_policy = "trusted_only"
        card = self.add(game.engine, "Chronomantic Escape", zone="hand", ref="escape")
        self.assert_closed(game, card)
        self.add(game.engine, "Grizzly Bears", seat="B", ref="bear")
        if not copy and not suspend:
            self.add(game.engine, "Raging Goblin", seat="B", zone="hand", ref="late")
            self.add(game.engine, "Mountain", seat="B", ref="red")
        walker = self.add(game.engine, "Jace Beleren", ref="jace")
        walker.counters["loyalty"] = 3
        other = self.add(game.engine, "Reverberate", seat="B", zone="hand") if copy else None
        if copy:
            self.add(game.engine, "Savannah Lions", ref="lion")
        self.prepare(game, mana={"C": 2 if suspend else 4, "W": 1 if suspend else 2})
        if copy:
            game.state.players["B"].mana_pool["R"] = 2
        self.checkpoint(game)
        if suspend:
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            action = next(x for x in actions if x["id"].startswith("suspend:escape:"))
            result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
            self.assertFalse(game.state.stack)
        else:
            self.cast(game, "A", card)
        return game, card.object_id, other

    def _advance(self, game, ready):
        for _ in range(800):
            if ready(game.state):
                return
            actor, = game.pending_principals()
            kind = game.state.pending_decision.kind
            if kind == "cleanup.discard":
                ctx = game.packet(actor, full=True)["decision"]["ctx"]
                command = {"action_id": "discard", "cards": [r["id"] for r in ctx["hand"][:ctx["count"]]]}
            elif kind == "combat.attackers":
                command = {"action_id": "attack", "attackers": {}}
            else:
                self.assertEqual("priority", kind)
                command = {"action_id": "pass"}
            result = scenario.accepted_action(self, game.act, actor, command)
        self.fail("Expected suspend or combat window")

    def test_restrict_player_only_and_allow_attack_on_their_planeswalker(self):
        game, oid, _ = self._game()
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        spell = game.state.cards[oid]
        self.assertEqual(("exile", 3), (spell.zone, spell.counters.get("time")))
        # The ruling applies the restriction at declaration, even for a
        # creature with haste that entered after the spell resolved.
        self._advance(game, lambda s: s.active_player == "B" and s.step == "main"
                      and s.pending_decision.kind == "priority")
        late = next(c for c in game.state.cards.values() if c.ref == "late")
        self.cast_for(game, "B", late, [])
        self.assertIsNone(self.resolve(game))
        self._advance(game, lambda s: s.active_player == "B" and s.pending_decision.kind == "combat.attackers")
        ctx = game.packet("pilot:B", full=True)["decision"]["ctx"]
        self.assertEqual({"C", "D", "jace"}, set(ctx["defenders"]))
        before = authoritative_state_hash(game.state)
        for ref in ("bear", "late"):
            self.assertFalse(game.act("pilot:B", {"action_id": "attack", "attackers": {ref: "A"}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:B", {"action_id": "attack", "attackers": {"bear": "jace", "late": "C"}})
        self.assertTrue(result.ok, result.summary)
        self.replay(game)

    def test_self_exile_expires_on_controller_turn_then_removes_one_time_counter(self):
        game, oid, _ = self._game()
        self.assertIsNone(self.resolve(game))
        def upkeep(s):
            return s.active_player == "A" and any(t.semantic_key == SUSPEND_UPKEEP_SEMANTIC_KEY for t in s.stack)
        self._advance(game, upkeep)
        self.resolve_top(game)
        self.assertEqual(2, game.state.cards[oid].counters["time"])
        self._advance(game, lambda s: s.active_player == "B" and s.pending_decision.kind == "combat.attackers")
        defenders = game.packet("pilot:B", full=True)["decision"]["ctx"]["defenders"]
        self.assertIn("A", defenders)
        self.replay(game)

    def test_special_action_and_three_upkeeps_offer_a_private_free_cast(self):
        game, oid, _ = self._game(suspend=True)
        self.assertEqual(3, game.state.cards[oid].counters["time"])
        self._advance(game, lambda s: s.active_player == "B" and s.pending_decision.kind == "combat.attackers")
        self.assertIn("A", game.packet("pilot:B", full=True)["decision"]["ctx"]["defenders"])
        self._advance(game, lambda s: s.pending_decision.kind == "selection.exile_cast")
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        self.assertEqual(0, game.state.cards[oid].counters.get("time", 0))
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "cast"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        declined = self.replay(game, load=True)
        result = scenario.accepted_action(self, declined.act, "pilot:A", {"action_id": "decline"})
        self.assertEqual("exile", declined.state.cards[oid].zone)
        self.assertEqual(0, declined.state.cards[oid].counters.get("time", 0))
        self.assertFalse(declined.state.stack)
        self.replay(declined)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "cast"})
        self.assertEqual("stack", game.state.cards[oid].zone)
        self.assertIsNone(self.resolve(game))
        live = game.state.cards[oid]
        self.assertEqual(("exile", 3), (live.zone, live.counters.get("time")))
        self.replay(game)

    def test_spell_copy_protects_its_controller_without_moving_original(self):
        game, oid, other = self._game(copy=True)
        original = game.state.stack[-1].ref
        self.cast_for(game, "B", other, [original])
        self.resolve_top(game)
        self.assertEqual("spell_copy", game.state.stack[-1].kind)
        self.resolve_top(game)
        self.assertEqual("stack", game.state.cards[oid].zone)
        self.assertNotIn("time", game.state.cards[oid].counters)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, game.state.cards[oid].counters.get("time"))
        self._advance(game, lambda s: s.active_player == "A" and s.pending_decision.kind == "combat.attackers")
        self.assertNotIn("B", game.packet("pilot:A", full=True)["decision"]["ctx"]["defenders"])
        self.replay(game)


class TestP2WireSa02(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = load_default_capability_registry()

    def test_p2_wire_sa_02_handlers_discovered(self) -> None:
        discovered = {
            name
            for handler in discover_p2_face_handlers(refresh=True)
            for name in handler.face_names
        }
        self.assertTrue(set(PRODUCTION_CARDS).isdisjoint(WIRED_CARDS))
        self.assertCountEqual(FAMILY_CARDS, {name for name, _ in _WIRED_CAP_SPECS})
        for name in WIRED_CARDS:
            self.assertIn(name, discovered)
        for name in PRODUCTION_CARDS:
            self.assertNotIn(name, discovered)

    def test_p2_wire_sa_02_all_cards_exact_with_caps(self) -> None:
        for name in FAMILY_CARDS:
            card = self.db.lookup(name)
            ir = compile_oracle_card(card, capability_registry=self.reg_with_caps, capability_profile="commander_review")
            self.assertEqual(ir.status, "exact", f"{name} expected exact, got {ir.status}")
            for face in ir.faces:
                self.assertTrue(face.exact, f"{name} face {face.face_name} not exact")
                self.assertEqual(face.residuals, ())
                for node in face.nodes:
                    self.assertTrue(node.exact)
                    if name in PRODUCTION_CARDS:
                        self.assertTrue(node.lowerable, (name, node.template_id))
                        self.assertFalse((node.template_id or "").startswith("p2-sa-02-"))
                    if node.template_id and node.template_id.startswith("p2-sa-02-"):
                        self.assertEqual(name == "Chronomantic Escape", node.lowerable)

    def test_p2_wire_sa_02_preserves_exact_nodes_untouched(self) -> None:
        kirk = self.db.lookup("Captain Kirk, Boldly Going")
        kirk_ir = compile_oracle_card(kirk, capability_registry=self.reg_with_caps, capability_profile="commander_review")
        self.assertEqual(kirk_ir.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(kirk_ir.faces[0].nodes[0].lowerable)
        _, anthem, search = kirk_ir.faces[0].nodes
        self.assertEqual("continuous-fixed-query-anthem-v2", anthem.template_id)
        self.assertEqual("permanent.enter", search.event)
        self.assertEqual("search_named_library_or_graveyard", search.effects[0]["op"])
        self.assertTrue(all(node.lowerable for node in (anthem, search)))

        escape = self.db.lookup("Chronomantic Escape")
        escape_ir = compile_oracle_card(escape, capability_registry=self.reg_with_caps, capability_profile="commander_review")
        self.assertEqual(escape_ir.faces[0].nodes[1].template_id, "fixed-public-cast-lifecycle-v1")
        self.assertTrue(escape_ir.faces[0].nodes[1].lowerable)

        troi = self.db.lookup("Cmdr. Troi, Outgoing Empath")
        troi_ir = compile_oracle_card(troi, capability_registry=self.reg_with_caps)
        self.assertEqual(troi_ir.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(troi_ir.faces[0].nodes[0].lowerable)

    def test_p2_wire_sa_02_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id in _WIRED_CAP_SPECS:
            card = self.db.lookup(card_name)
            reg_missing = registry_without_cap(_DEFAULT_REGISTRY_PATH, cap_id)
            ir_missing = compile_oracle_card(card, capability_registry=reg_missing, capability_profile="commander_review")
            blockers_missing = {
                b
                for f in ir_missing.faces
                for r in f.residuals
                for b in r.blockers
            }
            if card_name == "Colossal Clone Master":
                self.assertNotEqual("exact", ir_missing.status)
                self.assertTrue(ir_missing.material_residuals)
            else:
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

            ir_none = compile_oracle_card(card, capability_registry=None, capability_profile="commander_review")
            blockers_none = {
                b
                for f in ir_none.faces
                for r in f.residuals
                for b in r.blockers
            }
            if cap_id == BORG_INCURSION_CAPABILITY:
                self.assertNotEqual("exact", ir_none.status)
                self.assertTrue({"mechanic:cr-111-tokens", "mechanic:protection",
                                 "mechanic:cr-611-continuous-effects"} <= blockers_none, blockers_none)
            elif cap_id == CAPTAIN_KIRK_SEARCH_CAPABILITY:
                self.assertIn("mechanic:named-library-graveyard-search", blockers_none)
                self.assertNotEqual("exact", ir_none.status)
            elif card_name == "Colossal Clone Master":
                self.assertNotEqual("exact", ir_none.status)
                self.assertTrue(ir_none.material_residuals)
            else:
                self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_02_generated_programs(self) -> None:
        expected_counts = {
            "Borg Incursion": 1,
            "Captain Kirk, Boldly Going": 3,
            "Chief Montgomery Scott": 1,
            "Chronomantic Escape": 2,
            "Cmdr. Troi, Outgoing Empath": 2,
            "Colossal Clone Master": 1,
        }
        for name in FAMILY_CARDS:
            card = self.db.lookup(name)
            progs = generated_programs(
                self.db,
                card,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            for prog in progs:
                self.assertTrue(prog.key)
                self.assertTrue(prog.oracle_id)
            self.assertEqual(len(progs), expected_counts[name], f"{name}: {progs}")
            if name == "Colossal Clone Master":
                program, = progs
                self.assertEqual(("zone.change", "all"), (program.event, program.active_zone))
                self.assertIn(COLOSSAL_CLONE_MASTER_CAPABILITY, program.capability_dependencies)
                self.assertNotIn("activation.condition.shared_land_name", program.capability_dependencies)
            if name == "Chief Montgomery Scott":
                from quorune.rules.hand_entry_followup import distinct_land_entry_runtime_dependencies

                program, = progs
                self.assertEqual(("activate", "battlefield"), (program.event, program.active_zone))
                self.assertEqual("{6}, {T}", program.cost_schema["text"])
                self.assertTrue(program.cost_schema["tap_source"])
                self.assertEqual(["put_card_from_hand"], [effect["op"] for effect in program.effects])
                required = set(distinct_land_entry_runtime_dependencies(program))
                self.assertTrue({CHIEF_MONTGOMERY_SCOTT_CAPABILITY, "quantity_expression.distinct_public_names",
                                 "zone.move.fixed_private_hand_choice", "zone.change.destination_replacement",
                                 "counter.producer.distinct_land_hand_entry", "counter.placement.quantity_replacement",
                                 "activation.mana_cost.static_generic", "activation.tap_untap_cost.haste"} <= required)
                self.assertFalse({"zone.reanimate.entry_counters", "counter.producer.effect_entry",
                                  "activation.condition.shared_land_name"}.intersection(program.capability_dependencies))
                self.assertTrue(required <= set(program.capability_dependencies))

    def test_p2_wire_sa_02_ruling_borg_incursion(self) -> None:
        from quorune.rules.source_protection_choice_shapes import (
            ARTIFACT_CREATURE_PROTECTION_FIELD,
            validate_creature_protection_result,
        )

        card = self.db.lookup("Borg Incursion")
        program, = generated_programs(
            self.db, card, capability_registry=self.reg_with_caps, capability_profile="commander_review",
        )
        self.assertEqual(("resolve", "stack"), (program.event, program.active_zone))
        self.assertIn(BORG_INCURSION_CAPABILITY, program.capability_dependencies)
        creation, choice = program.effects
        self.assertEqual(("create_token", "Borg Token", 2),
                         (creation["op"], creation["name"], creation["quantity"]))
        self.assertEqual("Token Artifact Creature — Borg", creation["characteristics"]["type_line"])
        self.assertEqual("choose_option", choice["op"])
        self.assertEqual(set("WUBRG"), set(choice["then_by_choice"]))
        for color, outcomes in choice["then_by_choice"].items():
            grant, = outcomes
            self.assertEqual(color, grant["artifact_creature_protection_color"])
            self.assertEqual(("artifact", "creature"), tuple(grant["predicate"]["types_all"]))
            self.assertEqual("$controller", grant["predicate"]["controller"])
            self.assertEqual("modify_all_matching_permanents_until_end_of_turn", grant["op"])
            self.assertEqual(color, validate_creature_protection_result(
                grant, "$controller", ARTIFACT_CREATURE_PROTECTION_FIELD,
            ))
        blue, = choice["then_by_choice"]["U"]
        for invalid in ("C", "colorless"):
            with self.assertRaises(ValueError):
                validate_creature_protection_result(
                    {**blue, ARTIFACT_CREATURE_PROTECTION_FIELD: invalid},
                    "$controller", ARTIFACT_CREATURE_PROTECTION_FIELD,
                )

    def test_p2_wire_sa_02_ruling_captain_kirk_and_scott(self) -> None:
        self.assertEqual(
            captain_kirk_spacecraft_bonus(
                {"controller": "p1", "types": ("artifact", "creature"), "subtypes": ("Spacecraft",)},
                controller="p1",
            ),
            (3, 3),
        )
        self.assertEqual(
            captain_kirk_spacecraft_bonus(
                {"controller": "p1", "types": ("artifact",), "subtypes": ("Spacecraft",)},
                controller="p1",
            ),
            (0, 0),
        )
        self.assertTrue(
            is_captain_kirk_searchable_card({"name": STARSHIP_ENTERPRISE_NAME, "types": ("artifact",)})
        )
        self.assertTrue(
            is_captain_kirk_searchable_card({"name": "Plains", "supertypes": ("Basic",), "types": ("land",)})
        )
        self.assertFalse(is_captain_kirk_searchable_card({"name": "Sol Ring", "types": ("artifact",)}))

        gy_only = resolve_captain_kirk_search(
            controller="p1",
            searched_library=False,
            searched_graveyard=True,
            chosen_card={"object_id": "se1", "name": STARSHIP_ENTERPRISE_NAME, "types": ("artifact",)},
            chosen_zone="graveyard",
        )
        self.assertTrue(gy_only.moved_to_hand)
        self.assertFalse(gy_only.shuffled_library)

        lib_search = resolve_captain_kirk_search(
            controller="p1",
            searched_library=True,
            searched_graveyard=False,
            chosen_card=None,
            chosen_zone=None,
        )
        self.assertTrue(lib_search.shuffled_library)

        battlefield = [
            {"controller": "p1", "types": ("land",), "name": "Island"},
            {"controller": "p1", "types": ("land",), "name": "Island"},
            {"controller": "p1", "types": ("land",), "name": "Forest"},
            {"controller": "p1", "types": ("creature",), "name": "Dryad"},
            {"controller": "p2", "types": ("land",), "name": "Swamp"},
        ]
        self.assertEqual(count_differently_named_lands(battlefield, controller="p1"), 2)

        both = resolve_chief_montgomery_scott(
            controller="p1",
            chosen_hand_card={"object_id": "sc1", "types": ("artifact", "creature"), "subtypes": ("Spacecraft",)},
            battlefield=battlefield,
        )
        self.assertEqual(both.plus_one_counters, 2)
        self.assertEqual(both.charge_counters, 2)

        non_crea = resolve_chief_montgomery_scott(
            controller="p1",
            chosen_hand_card={"object_id": "sc2", "types": ("artifact",), "subtypes": ("Spacecraft",)},
            battlefield=battlefield,
        )
        self.assertEqual(non_crea.plus_one_counters, 0)
        self.assertEqual(non_crea.charge_counters, 2)

        with self.assertRaises(ValueError):
            resolve_chief_montgomery_scott(
                controller="p1",
                chosen_hand_card={"object_id": "x1", "types": ("instant",), "subtypes": ()},
                battlefield=battlefield,
            )

    def test_p2_wire_sa_02_ruling_chronomantic_escape_and_troi(self) -> None:
        state = resolve_chronomantic_escape(controller="p1")
        self.assertEqual(state.exiled_with_time_counters, 3)
        self.assertFalse(
            can_attack_defender_with_chronomantic_escape(
                state, current_turn_owner="p2", defender_kind="player", defender_id="p1"
            )
        )
        self.assertTrue(
            can_attack_defender_with_chronomantic_escape(
                state, current_turn_owner="p2", defender_kind="planeswalker", defender_id="pw_p1"
            )
        )
        self.assertTrue(
            can_attack_defender_with_chronomantic_escape(
                state, current_turn_owner="p1", defender_kind="player", defender_id="p1"
            )
        )

        cast_res = resolve_cmdr_troi(
            controller="p1",
            target_opponent="p2",
            active_player="p2",
            chosen_spell={"object_id": "s1", "name": "Fireball", "has_x": True, "modal": True},
        )
        self.assertEqual(cast_res.effective_x, 0)
        self.assertFalse(cast_res.copy_is_cast)
        self.assertTrue(cast_res.copy_resolves_before_original)
        self.assertFalse(cast_res.copy_token_counts_as_created)
        self.assertTrue(cast_res.copy_inherits_mode)
        self.assertFalse(cast_res.alternative_costs_allowed)
        self.assertFalse(cast_res.controller_drew_card)

        declined = resolve_cmdr_troi(
            controller="p1",
            target_opponent="p2",
            active_player="p2",
            chosen_spell=None,
        )
        self.assertTrue(declined.controller_drew_card)
        with self.assertRaises(ValueError):
            resolve_cmdr_troi(controller="p1", target_opponent="p2", active_player="p3", chosen_spell=None)

    def test_p2_wire_sa_02_ruling_colossal_clone_master(self) -> None:
        battlefield = [
            {"controller": "p1", "types": ("land",), "name": "Island"},
            {"controller": "p1", "types": ("land",), "name": "Plains"},
            {"controller": "p1", "types": ("land",), "name": "Island"},
            {"controller": "p1", "types": ("land",), "name": "Command Tower"},
        ]
        target = {
            "name": "Modified Token",
            "supertypes": ("Legendary",),
            "types": ("creature",),
            "subtypes": ("Human",),
            "power": 99,
            "toughness": 99,
            "copiable_values": {
                "name": "Hydra Hero",
                "supertypes": ("Legendary",),
                "types": ("creature",),
                "subtypes": ("Hydra",),
                "mana_cost": "{X}{G}{G}",
                "power": 0,
                "toughness": 0,
            },
        }
        copied = compute_colossal_clone_copy(
            controller="p1",
            target_creature=target,
            battlefield=battlefield,
        )
        self.assertEqual(copied.name, "Hydra Hero")
        self.assertNotIn("Legendary", copied.supertypes)
        self.assertEqual(copied.power, 3)
        self.assertEqual(copied.toughness, 3)
        self.assertEqual(copied.effective_x, 0)
        self.assertTrue(copied.copied_from_copiable_values)

        unchosen = compute_colossal_clone_copy(
            controller="p1",
            target_creature=None,
            battlefield=battlefield,
        )
        self.assertEqual(unchosen.name, "Colossal Clone Master")
        self.assertEqual(unchosen.power, 0)
        self.assertEqual(unchosen.toughness, 0)
        self.assertFalse(unchosen.has_distinct_lands_cda)
