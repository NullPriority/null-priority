"""Independent predefined artifact expectations from the November rules."""
import unittest
from inherited_composition_fixture import InheritedNativeFixture
from quorune.record import authoritative_state_hash
import test_aerid_konstrari_c9 as aerid
import test_controlled_token_arrival_counters as arrival
import test_target_recipient_results as recipient
from damage_replacement_support import DamageReplacementPipelineBase

from quorune.abilities import ActivatedAbility
from quorune.compiler.token_templates import fixed_token_creation_effect_template
from quorune.standard_token_abilities import standard_token_characteristics


class ArtifactTokenContractTests(unittest.TestCase):
    def ability(self, subtype, generic, *, tap=True, sorcery=False):
        template = fixed_token_creation_effect_template(f"Create a {subtype} token.")
        effect = template.effect
        self.assertEqual(subtype + " Token", effect["name"])
        definition = effect["characteristics"]
        values = standard_token_characteristics(definition)
        self.assertEqual("Token Artifact — " + subtype, values["type_line"])
        self.assertFalse(values.get("colors"))
        [raw] = values["activated_abilities"]
        ability = ActivatedAbility.from_dict(raw)
        self.assertEqual(("battlefield",), ability.zones)
        self.assertEqual({"GENERIC": generic} if generic else {},
                         {k: v for k, v in ability.mana.items() if v})
        self.assertTrue(ability.sacrifice_source)
        self.assertEqual(tap, ability.tap_source)
        self.assertEqual(sorcery, ability.sorcery_speed)
        self.assertEqual(["discard_one"] if subtype == "Blood" else [],
                         [cost.kind for cost in ability.choices])
        with self.assertRaises(ValueError):
            standard_token_characteristics(dict(definition, activated_ability_profile="unknown"))
        return ability

    def test_closure_w215_08_ArtifactTokenContractTests_gold_and_treasure_require_distinct_costs_and_exactly_five_outputs(self):
        for subtype in ("Gold", "Treasure"):
            with self.subTest(subtype=subtype):
                ability = self.ability(subtype, 0, tap=subtype == "Treasure")
                self.assertTrue(ability.mana_ability)
                self.assertCountEqual([{color: 1} for color in "WUBRG"],
                                      [{k: v for k, v in mode.bundle.items() if v}
                                       for mode in ability.fixed_mana_outputs])

    def test_closure_w215_08_ArtifactTokenContractTests_heartwood(self):
        from quorune.rules.red_green_mana_token import token_effect
        values = standard_token_characteristics(token_effect()["characteristics"])
        self.assertEqual("Token Artifact — Heartwood", values["type_line"])
        self.assertCountEqual(["R", "G"], values["colors"])
        [raw] = values["activated_abilities"]
        ability = ActivatedAbility.from_dict(raw)
        self.assertTrue(ability.mana_ability)
        self.assertTrue(ability.tap_source)
        self.assertFalse(ability.sacrifice_source)
        self.assertFalse(any(ability.mana.values()))
        self.assertCountEqual([{"R": 1}, {"G": 1}],
                              [{k: v for k, v in mode.bundle.items() if v}
                               for mode in ability.fixed_mana_outputs])

    def test_closure_w215_08_ArtifactTokenContractTests_food(self):
        self.assertEqual("builtin:gain-life:3", self.ability("Food", 2).builtin_semantic_key)

    def test_closure_w215_08_ArtifactTokenContractTests_blood(self):
        ability = self.ability("Blood", 1)
        self.assertEqual("hand", ability.choices[0].zone)
        self.assertEqual("builtin:draw:1", ability.builtin_semantic_key)

    def test_closure_w215_08_ArtifactTokenContractTests_lander(self):
        self.assertEqual("builtin:fixed-basic-land-search:1:tapped",
                         self.ability("Lander", 2).builtin_semantic_key)

    def test_closure_w215_08_ArtifactTokenContractTests_map(self):
        ability = self.ability("Map", 1, sorcery=True)
        self.assertEqual("builtin:explore-target", ability.builtin_semantic_key)
        self.assertEqual("you", ability.target_schema["controller"])
        self.assertTrue(ability.target_schema["creature"])
        self.assertEqual(1, ability.target_schema["count"])

    def test_closure_w215_08_ArtifactTokenContractTests_mutagen(self):
        ability = self.ability("Mutagen", 1, sorcery=True)
        self.assertEqual("builtin:fixed-target-counter:+1/+1:1", ability.builtin_semantic_key)
        self.assertNotIn("controller", ability.target_schema)
        self.assertEqual(["creature"], list(ability.target_schema["types_any"]))
        self.assertEqual(1, ability.target_schema["count"])


class ColorContractTests(unittest.TestCase):
    def test_closure_w215_08_ColorContractTests_exact_color_domain(self):
        from quorune.entry_designations import EntryDesignationKind, validate_designation
        kind = EntryDesignationKind.COLOR
        self.assertCountEqual(tuple("WUBRG"), kind.values)
        for value in "WUBRG":
            self.assertEqual(value, validate_designation(kind, value))
        for invalid in ("C", "colorless", "multicolored", "WU", "", None):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                validate_designation(kind, invalid)

    def test_closure_w215_08_ColorContractTests_every_color_subset(self):
        from itertools import combinations
        from types import SimpleNamespace
        from quorune.object_query import ObjectQueryResult, ObjectQuerySpec, query_objects
        from quorune.qualified_hexproof import qualified_hexproof_prohibits
        spec = ObjectQuerySpec(zones=("battlefield",), colorless=True)
        rows = []
        for size in range(6):
            for colors in combinations("WUBRG", size):
                with self.subTest(colors=colors):
                    source = SimpleNamespace(colors=colors)
                    for quality, expected in (("monocolored", size == 1), ("multicolored", size >= 2)):
                        self.assertEqual(expected, qualified_hexproof_prohibits(
                            ["hexproof from " + quality], source))
                    key = "subset-" + str(len(rows))
                    row = ObjectQueryResult(key, key, "Object", "A", "A", "battlefield", colors=colors)
                    rows.append(row)
                    self.assertEqual(size == 0, bool(tuple(query_objects((row,), spec))))
        self.assertEqual(32, len(rows))
        self.assertEqual((rows[0],), query_objects(tuple(rows), spec))
        self.assertEqual((rows[0],), query_objects(tuple(reversed(rows)), spec))


class PlayerContractTests(unittest.TestCase):
    def test_closure_w215_08_PlayerContractTests_duel_opponents_are_reciprocal_and_exclude_self(self):
        from common import load_assets, make_session, keep_all
        db, mishra, zimone = load_assets()
        self.addCleanup(db.close)
        game = make_session(db, mishra, zimone, players=2, seed=2150802)
        keep_all(game)
        engine = game.engine
        schema = {"zones": ["player"], "categories": ["player"],
                  "player_relation": "opponent", "count": 1}
        for actor, other in (("A", "B"), ("B", "A")):
            public = engine._public_target_schema(actor, schema, source_ref=None)
            self.assertEqual([other], list(public["legal_refs"]))
            self.assertNotIn(actor, public["legal_refs"])


class MapTimingTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(recipient.TargetRecipientNativeTests.setUpClass.__func__)
    tokens = recipient.TargetRecipientNativeTests.tokens
    reject = recipient.TargetRecipientNativeTests.reject

    def test_second_map_waits_for_empty_stack_and_rejects_foreign_creature(self):
        game = self.session(2230801)
        spell = self.add(game.engine, "Get Lost", zone="hand")
        victim = self.add(game.engine, "Grizzly Bears", seat="B", ref="map-victim")
        own = self.add(game.engine, "Grizzly Bears", seat="B", ref="map-own")
        foreign = self.add(game.engine, "Grizzly Bears", seat="C", ref="map-foreign")
        for ref in ("map-first-land", "map-second-land"):
            self.add(game.engine, "Wastes", seat="B", ref=ref)
        self.prepare(game, mana={"C": 1, "W": 1})
        self.checkpoint(game)
        self.cast(game, "A", spell, targets=[victim.ref])
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda s: s.state.active_player == "B"
                   and s.state.phase == "precombat_main" and s.state.priority_player == "B")
        first, second = self.tokens(game, "B")

        def offers():
            return {row["id"] for row in game.packet("pilot:B", full=True)
                    ["decision"]["ctx"]["legal"]["actions"]}

        def command(token, target):
            return {"action_id": "activate:" + token.ref + ":ab1",
                    "targets": [target.ref], "pay": "auto"}

        second_command = command(second, own)
        self.assertIn(second_command["action_id"], offers())
        self.reject(game, "B", command(second, foreign))
        before = len(game.state.players["B"].zones["hand"])
        self.assertTrue(game.act("pilot:B", command(first, own)).ok)
        self.priority(game, "B")
        self.assertTrue(game.state.stack)
        self.assertNotIn(second_command["action_id"], offers())
        self.reject(game, "B", second_command)
        self.assertIsNone(self.resolve(game))
        self.priority(game, "B")
        self.assertIn(second_command["action_id"], offers())
        self.assertTrue(game.act("pilot:B", second_command).ok)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([], self.tokens(game, "B"))
        self.assertEqual(before + 2, len(game.state.players["B"].zones["hand"]))
        self.replay(game, load=True)


class HeartwoodPaymentTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(aerid.AeridKonstrariC9Tests.setUpClass.__func__)

    def test_heartwood_rejects_other_outputs_and_taps_once_for_either_color(self):
        for color in "RG":
            with self.subTest(color=color):
                game = self.session(2230802)
                source = self.add(game.engine, "Aerid Konstrari", zone="hand")
                self.prepare(game, mana={"C": 1, "R": 1, "G": 2})
                self.checkpoint(game)
                self.cast(game, "A", source)
                self.assertIsNone(self.resolve(game))
                self.priority(game, "A")
                token, = (card for card in game.state.cards.values()
                          if card.is_token and card.zone == "battlefield")
                data = game.engine._effective_card_data(token)
                self.assertEqual({"R", "G"}, set(data["colors"]))
                self.assertEqual("Token Artifact — Heartwood", data["type_line"])
                action = next(row["id"] for row in game.packet("pilot:A", full=True)
                              ["decision"]["ctx"]["legal"]["actions"]
                              if row["id"].startswith("activate:" + token.ref + ":"))
                before = authoritative_state_hash(game.state)
                for invalid in ({"W": 1}, {"U": 1}, {"B": 1}, {"C": 1}, {"R": 1, "G": 1}):
                    self.assertFalse(game.act("pilot:A", {"action_id": action, "mana_output": invalid}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                cmd = {"action_id": action, "mana_output": {color: 1}}
                self.assertTrue(game.act("pilot:A", cmd).ok)
                self.assertFalse(game.state.stack)
                self.assertEqual({color: 1}, {k: v for k, v in game.state.players["A"].mana_pool.items() if v})
                live = game.state.cards[token.object_id]
                self.assertEqual("battlefield", live.zone)
                self.assertTrue(live.tapped)
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", cmd).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.replay(game, load=True)


class SpellCopyReplacementTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(arrival.ControlledTokenArrivalCounterTests.setUpClass.__func__)
    assert_champion_trigger = arrival.ControlledTokenArrivalCounterTests.assert_champion_trigger

    def test_parallel_lives_doubles_creation_but_not_copy_as_token_entry(self):
        for copy_spell in (False, True):
            with self.subTest(copy_spell=copy_spell):
                game = self.session(2230803)
                champion = self.add(game.engine, "Woodland Champion")
                doubler = self.add(game.engine, "Parallel Lives")
                for card in (champion, doubler):
                    self.assert_closed(game, card)
                if copy_spell:
                    body = self.add(game.engine, "Grizzly Bears", zone="hand")
                    copier = self.add(game.engine, "Double Major", zone="hand")
                    self.prepare(game, mana={"C": 1, "G": 2, "U": 1})
                    self.checkpoint(game)
                    self.cast_for(game, "A", body, reserve={"G": 1, "U": 1})
                    self.cast_for(game, "A", copier, [game.state.stack[-1].ref])
                    self.resolve_top(game)
                    copy_id = next(item.card_object_id for item in game.state.stack
                                   if item.kind == "spell_copy")
                    expected = 1
                else:
                    alarm = self.add(game.engine, "Raise the Alarm", zone="hand")
                    self.prepare(game, mana={"C": 1, "W": 1})
                    self.checkpoint(game)
                    self.cast(game, "A", alarm)
                    expected = 4
                self.resolve_top(game)
                tokens = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
                self.assertEqual(expected, len(tokens))
                if copy_spell:
                    self.assertEqual(copy_id, tokens[0].object_id)
                    self.assertFalse(any(e.code == "token.create" for e in game.state.events))
                members = self.assert_champion_trigger(game, champion, expected)
                self.assertCountEqual([c.logical_object_id for c in tokens], members)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(expected, game.state.cards[champion.object_id].counters.get("+1/+1"))
                self.replay(game, load=True)


class DamageIdentityTests(DamageReplacementPipelineBase):
    def test_command_and_graveyard_sources_keep_distinct_identities_after_doubling(self):
        from common import find_fixture_card
        from quorune.damage import damage_proposal, resolve_damage_batch

        game = self.session(2230804, players=4)
        engine = game.engine
        ring = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(ring.object_id, "graveyard", log=False)
        ring = game.state.cards[ring.object_id]
        commander = next(card for card in game.state.cards.values()
                         if card.owner == "A" and card.is_commander and card.zone == "command")
        furnace = self.add_permanent(engine, seat="A", name="Furnace of Rath", ref="identity-doubler")
        sources = {"B": commander, "C": ring}
        proposals = [
            damage_proposal(engine, proposal_id="remote-" + target, actor="A",
                            source_ref=source.ref, target=target, amount=1,
                            combat=False, reason="remote damage identity")
            for target, source in sources.items()
        ]
        self.assertEqual(["command", "graveyard"], [p.source.zone for p in proposals])
        result = resolve_damage_batch(engine, proposals)
        self.assertEqual(2, len(result.events))
        self.assertCountEqual(sources.keys(), [e.target for e in result.events])
        for event in result.events:
            card = sources[event.target]
            self.assertEqual((card.ref, card.object_id, card.logical_object_id, card.oracle_id),
                             (event.source, event.source_object_id, event.source_logical_object_id,
                              event.source_oracle_id))
            self.assertNotEqual(furnace.object_id, event.source_object_id)
            self.assertEqual(card.is_commander, event.source_is_commander)
            self.assertEqual((1, 2, 0), (event.assigned_amount, event.dealt_amount, event.prevented_amount))
        self.assertEqual([40, 38, 38, 40], [game.state.players[p].life for p in "ABCD"])
