import scenario_protocol_fixture as scenario
from types import SimpleNamespace
from unittest.mock import patch
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.record import authoritative_state_hash
from quorune.rules import cast_creature_set_spell_copy as rules
from quorune.semantic_choices import cast_creature_set_copy as choice


class CastCreatureSetCopyTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="cast-creature-set-copy.sqlite3",
        sources=("cast-creature-set-copy-cards.json",),
        deck_name="Fixed receiver spell copies",
    )

    def board(self, seed, source_name, spell_name, *, actor):
        game = self.session(seed)
        source = self.add(game.engine, source_name, seat="A")
        spell = self.add(game.engine, spell_name, seat=actor, zone="hand")
        for card in (source, spell):
            self.assert_closed(game, card)
        return game, source, spell

    def order(self, game, actor, refs):
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.choice", [actor]), (pending.kind, pending.actors))
        schema = pending.payload_by_actor[actor]["legal_actions"][0]["choice_schema"]
        self.assertCountEqual(refs, schema["legal_refs"])

    def decide(self, game, actor, **fields):
        result = scenario.accepted_action(self, game.act, "pilot:" + actor, {"action_id": "choose", **fields})

    def copies(self, game):
        return [item for item in game.state.stack if item.kind == "spell_copy"]

    def test_actual_zada_replaces_every_slot_and_replays_the_selected_order(self):
        game, source, spell = self.board(707100601, "Zada, Hedron Grinder", "Martial Glory", actor="A")
        first = self.add(game.engine, "Grizzly Bears")
        second = self.add(game.engine, "Hill Giant")
        outsider = self.add(game.engine, "Hill Giant", seat="B", ref="opposing-giant")
        scenario.prepare_checkpoint(self, game, mana={"R": 1, "W": 1})
        self.cast_for(game, "A", spell, [source.ref, source.ref])
        self.assertEqual(1, self.trigger_count(game, source))
        self.order(game, "A", [first.ref, second.ref])
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        for actor, action in (
            ("A", {"order": [first.ref]}),
            ("A", {"order": [first.ref, first.ref]}),
            ("A", {"order": [first.ref, outsider.ref]}),
            ("A", {"order": [first.ref, second.ref], "targets": [outsider.ref]}),
            ("B", {"order": [first.ref, second.ref]}),
        ):
            with self.subTest(actor=actor, action=action):
                self.assertFalse(game.act("pilot:" + actor, {"action_id": "choose", **action}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))

        order = sorted((first.ref, second.ref), reverse=True)
        self.decide(game, "A", order=order)
        copies = self.copies(game)
        self.assertEqual([("A", [ref, ref]) for ref in order],
                         [(item.controller, item.targets) for item in copies], "selected copy placement order")
        original, = (item for item in game.state.stack if item.kind == "spell")
        self.assertEqual([source.ref, source.ref], original.targets)
        for copy, ref in zip(copies, order, strict=True):
            self.assertEqual({group: [ref for _ in slots] for group, slots in original.context["target_groups"].items()},
                             copy.context["target_groups"])
        self.assertEqual(0, self.trigger_count(game, source))
        self.resolve_top(game)
        top = next(card for card in (first, second) if card.ref == order[-1])
        previous = next(card for card in (first, second) if card.ref == order[0])
        self.assertEqual((6 if top == second else 5), game.engine._numeric_stat(top.object_id, "power"))
        self.assertEqual((3 if previous == second else 2), game.engine._numeric_stat(previous.object_id, "power"))
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_actual_mirrorwing_uses_the_original_caster_and_current_original_legality(self):
        game, source, spell = self.board(707100602, "Mirrorwing Dragon", "Giant Growth", actor="B")
        first = self.add(game.engine, "Grizzly Bears", seat="B")
        second = self.add(game.engine, "Hill Giant", seat="B")
        restricted = self.add(game.engine, "Gladecover Scout", seat="B")
        self.add(game.engine, "Hill Giant", seat="A", ref="dragon-controller-giant")
        self.add(game.engine, "Grizzly Bears", seat="C", ref="thief-bears")
        takeover = self.add(game.engine, "Aethersnatch", seat="C", zone="hand")
        self.assert_closed(game, restricted)
        self.assert_closed(game, takeover)
        self.prepare(game, actor="B", active="B", mana={"G": 1})
        game.state.players["C"].mana_pool.update({"C": 4, "U": 2})
        self.checkpoint(game)
        self.cast_for(game, "B", spell, [source.ref])
        self.assertEqual(1, self.trigger_count(game, source))
        original = next(item for item in game.state.stack if item.kind == "spell")
        self.cast_for(game, "C", takeover, [original.ref])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["C"]), (pending.kind, pending.actors))
        self.decide(game, "C")
        original = next(item for item in game.state.stack if item.kind == "spell")
        self.assertEqual("C", original.controller)
        self.order(game, "B", [first.ref, second.ref])
        self.decide(game, "B", order=[second.ref, first.ref])
        self.assertEqual([("B", [second.ref]), ("B", [first.ref])],
                         [(item.controller, item.targets) for item in self.copies(game)])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.engine._numeric_stat(restricted.object_id, "power"))
        self.assertEqual(5, game.engine._numeric_stat(first.object_id, "power"))
        self.replay(game, load=True)

    def test_actual_mirrorwing_creates_one_legal_copy_without_asking_for_order(self):
        game, source, spell = self.board(707100603, "Mirrorwing Dragon", "Cast Down", actor="B")
        eligible = self.add(game.engine, "Grizzly Bears", seat="B")
        legend = self.add(game.engine, "Isamaru, Hound of Konda", seat="B")
        outsider = self.add(game.engine, "Hill Giant", seat="A")
        scenario.prepare_checkpoint(self, game, actor="B", active="B", mana={"C": 1, "B": 1})
        self.cast_for(game, "B", spell, [source.ref])
        self.assertEqual(1, self.trigger_count(game, source))
        self.resolve_top(game)
        copy, = self.copies(game)
        self.assertEqual(("B", [eligible.ref]), (copy.controller, copy.targets))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("graveyard", "battlefield", "battlefield"),
                         tuple(game.state.cards[card.object_id].zone for card in (eligible, legend, outsider)))
        self.replay(game, load=True)

    def test_actual_zada_rejects_other_casters_other_targets_and_permanent_spells(self):
        for rejected, seed in (("other caster", 707100604), ("second target", 707100605), ("Aura", 707100606)):
            with self.subTest(rejected=rejected):
                actor, spell_name, mana = {
                    "other caster": ("B", "Giant Growth", {"G": 1}),
                    "second target": ("A", "Martial Glory", {"R": 1, "W": 1}),
                    "Aura": ("A", "Holy Strength", {"W": 1}),
                }[rejected]
                game, source, spell = self.board(seed, "Zada, Hedron Grinder", spell_name, actor=actor)
                other = self.add(game.engine, "Grizzly Bears")
                targets = [source.ref, other.ref] if rejected == "second target" else [source.ref]
                scenario.prepare_checkpoint(self, game, actor=actor, active=actor, mana=mana)
                self.cast_for(game, actor, spell, targets)
                self.assertEqual(0, self.trigger_count(game, source))
                self.assertIsNone(self.resolve(game))
                self.assertFalse(self.copies(game))
                self.replay(game, load=True)

    def test_actual_mirrorwing_copies_after_the_original_is_countered(self):
        game, source, spell = self.board(707100607, "Mirrorwing Dragon", "Giant Growth", actor="B")
        receiver = self.add(game.engine, "Grizzly Bears", seat="B")
        counterspell = self.add(game.engine, "Counterspell", seat="D", zone="hand")
        self.assert_closed(game, counterspell)
        self.prepare(game, actor="B", active="B", mana={"G": 1})
        game.state.players["D"].mana_pool.update({"U": 2})
        self.checkpoint(game)
        self.cast_for(game, "B", spell, [source.ref])
        self.assertEqual(1, self.trigger_count(game, source))
        subject = next(item for item in game.state.stack if item.kind == "spell")
        self.cast_for(game, "D", counterspell, [subject.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual([("B", [receiver.ref])], [(copy.controller, copy.targets) for copy in self.copies(game)])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(5, game.engine._numeric_stat(receiver.object_id, "power"))
        self.replay(game, load=True)

    def test_actual_mirrorwing_skips_a_departed_caster(self):
        game, source, spell = self.board(707100608, "Mirrorwing Dragon", "Giant Growth", actor="B")
        self.add(game.engine, "Grizzly Bears", seat="B")
        self.add(game.engine, "Hill Giant", seat="A")
        scenario.prepare_checkpoint(self, game, actor="B", active="B", mana={"G": 1})
        self.cast_for(game, "B", spell, [source.ref])
        self.assertEqual(1, self.trigger_count(game, source))
        self.priority(game, "B")
        result = game.act("pilot:B", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(game.state.players["B"].in_game)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self.copies(game))
        self.replay(game, load=True)

    def test_copy_scope_requires_its_exact_cast_trigger_and_actor_reference(self):
        effect = rules.cast_creature_set_copy_effect(rules.OBSERVED_CASTER)
        base = {
            "effects": (effect,), "event": "spell.cast", "active_zone": "battlefield",
            "target_schema": None, "cost_schema": None, "coverage": (),
            "event_condition": rules.cast_creature_set_copy_condition(rules.OBSERVED_CASTER),
        }
        self.assertIn(rules.CAST_CREATURE_SET_COPY_CAPABILITY,
                      rules.cast_creature_set_copy_program_dependencies(SimpleNamespace(**base)))
        for changes in (
            {"effects": ({**effect, "player": "$controller"},)},
            {"effects": ({**effect, rules.CAST_CREATURE_SET_COPY_FIELD: True},)},
            {"event_condition": rules.cast_creature_set_copy_condition(rules.ABILITY_CONTROLLER)},
            {"target_schema": {}},
            {"event": "spell.copy"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                rules.cast_creature_set_copy_program_dependencies(SimpleNamespace(**{**base, **changes}))

    def test_actual_zada_kills_reversing_the_copy_placement_order(self):
        original = choice._copy_intents

        def reverse(effect, order, plans, query):
            return original(effect, tuple(reversed(order)), plans, query)

        with patch.object(choice, "_copy_intents", side_effect=reverse):
            with self.assertRaisesRegex(AssertionError, "selected copy placement order"):
                self.test_actual_zada_replaces_every_slot_and_replays_the_selected_order()


class PaidQualifiedCastCopyTests(InheritedNativeFixture, unittest.TestCase):
    cards = [
        {"oracle_id": "2b08e5f7-c771-4e03-8560-15de6a8bec71", "name": "Cloven Casting",
         "mana_cost": "{5}{U}{R}", "cmc": 7, "type_line": "Enchantment",
         "oracle_text": ("Whenever you cast a multicolored instant or sorcery spell, "
                         "you may pay {1}. If you do, copy that spell. You may choose new targets for the copy."),
         "power": None, "toughness": None, "loyalty": None, "defense": None,
         "colors": ["R", "U"], "color_identity": ["R", "U"], "keywords": [], "produced_mana": [],
         "layout": "normal", "released_at": "2009-04-30", "faces": [],
         "legalities": {
             "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal", "competitivebrawl": "not_legal",
             "duel": "legal", "future": "not_legal", "gladiator": "not_legal", "historic": "not_legal",
             "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
             "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal", "pioneer": "not_legal",
             "predh": "legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
             "timeless": "not_legal", "tlr": "not_legal", "vintage": "legal",
         }},
        {"oracle_id": "3c067dbb-934b-4ebb-a656-8541349a4b2a", "name": "Reflective Golem",
         "mana_cost": "{3}", "cmc": 3, "type_line": "Artifact Creature — Golem",
         "oracle_text": ("Whenever you cast an instant or sorcery spell that targets only this creature, "
                         "you may pay {2}. If you do, copy that spell. You may choose new targets for the copy."),
         "power": "2", "toughness": "3", "loyalty": None, "defense": None,
         "colors": [], "color_identity": [], "keywords": [], "produced_mana": [],
         "layout": "normal", "released_at": "2021-04-23", "faces": [],
         "legalities": {
             "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
             "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal",
             "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
             "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal", "pioneer": "legal",
             "predh": "not_legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
             "timeless": "legal", "tlr": "legal", "vintage": "legal",
         }},
    ]
    rulings = [
        {"oracle_id": "2b08e5f7-c771-4e03-8560-15de6a8bec71", "published_at": "2009-05-01", "source": "wotc",
         "comment": ("Abilities that trigger when a spell is cast (such as this ability or cascade) won’t "
                     "trigger when you create a copy this way.")},
        {"oracle_id": "2b08e5f7-c771-4e03-8560-15de6a8bec71", "published_at": "2009-05-01", "source": "wotc",
         "comment": ("If a modal spell is copied, the copy will have the same mode as the original.")},
        {"oracle_id": "2b08e5f7-c771-4e03-8560-15de6a8bec71", "published_at": "2009-05-01", "source": "wotc",
         "comment": ("The copy will have the same targets as the spell it’s copying unless you choose new "
                     "ones. You may change any number of the targets, including all of them or none of them. "
                     "The new targets must be legal.")},
        {"oracle_id": "2b08e5f7-c771-4e03-8560-15de6a8bec71", "published_at": "2009-05-01", "source": "wotc",
         "comment": ("This ability triggers only once for each multicolored instant or sorcery spell you "
                     "cast. You can’t use a single Cloven Casting to copy the same spell twice.")},
        {"oracle_id": "2b08e5f7-c771-4e03-8560-15de6a8bec71", "published_at": "2009-05-01", "source": "wotc",
         "comment": ("You can copy the spell that caused Cloven Casting’s ability to trigger even if it’s "
                     "been countered by the time that ability resolves.")},
    ]
    casting, golem = (row["name"] for row in cards)

    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from fixture_db_support import write_fixture_card_subset
        from native_database_fixture import finish_bound_native_database
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        source = folder / "paid-qualified-cast-copy.json"
        source.write_text(json.dumps({
            "schema_version": 1, "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": cls.cards, "rulings": cls.rulings,
        }), encoding="utf-8")
        support = [
            write_fixture_card_subset(fixtures, folder, basename + "-cards.json", names)
            for basename, names in (
                ("source-cast-copy", {"Giant Growth", "Holy Strength", "Martial Glory", "Plains", "Counterspell"}),
                ("activation-target-view", {"Island", "Mountain", "Sol Ring"}),
                ("activation-public-state", {"Swamp"}),
                ("paid-event-copy", {"Mendicant Core, Guidelight"}),
                ("fixed-nonrepeating-modal", {"Kolaghan's Command"}),
                ("ability-source-counter", {"Supreme Verdict"}),
            )
        ]
        database = folder / "paid-qualified-cast-copy.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", source, *support], database)
        finish_bound_native_database(cls, database, deck_name="Paid qualified spell copies")

    def _lands(self, game, seat, *names):
        return [self.add(game.engine, name, seat=seat, ref=f"{seat}-land-{index}")
                for index, name in enumerate(names)]

    def _reload(self, game):
        resumed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(resumed.state))
        return resumed

    def _offer(self, game, source, private):
        import json

        self.assertEqual(1, self.trigger_count(game, source))
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        for seat in "BCD":
            packet = game.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(private.ref, json.dumps(packet))
        return self._reload(game)

    def _pay(self, game, lands, amount, *, accept=True):
        from test_paid_event_spell_copy import PaidEventCopyNativeTests

        def tapped():
            return sum(game.state.cards[land.object_id].tapped for land in lands)

        before = tapped()
        PaidEventCopyNativeTests.pay(self, game, accept)
        self.assertEqual(amount if accept else 0, tapped() - before)

    def _copy(self, game, source, targets, *, illegal=None):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash
        from test_paid_event_spell_copy import PaidEventCopyNativeTests

        if illegal is not None:
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:A", {"action_id": "choose", "targets": illegal},
            )
        if targets:
            PaidEventCopyNativeTests.retarget(self, game, targets)
        copy, = (item for item in game.state.stack if item.kind == "spell_copy")
        self.assertEqual(("A", targets), (copy.controller, copy.targets))
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual(copy.ref, game.state.stack[-1].ref)
        return copy

    def test_exact_cast_predicates_require_the_single_copy_and_payment_owners(self):
        from dataclasses import replace
        from quorune.event_spell_copy_model import EVENT_SPELL_COPY_CAPABILITY, event_spell_copy_effect
        from quorune.oracle_ir import compile_oracle_card
        from test_controller_creature_keyword_absence import register_card

        def compile_record(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        withdraw = self.verified_dependency_withdrawal()
        predicates = (
            {"all": [{"field": "controller", "op": "eq", "value": "$source.controller"},
                     {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
                     {"field": "colors", "op": "count_gte", "value": 2}]},
            rules.cast_creature_set_copy_condition(rules.ABILITY_CONTROLLER),
        )
        for cost, (row, predicate) in enumerate(zip(self.cards, predicates, strict=True), start=1):
            with self.subTest(name=row["name"]):
                card = self.db.lookup(row["name"], fuzzy=False)
                self.assertEqual(row["oracle_id"], card.oracle_id)
                ir = compile_record(card)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertEqual(row["oracle_text"], card.oracle_text[node.span.start:node.span.end])
                self.assertEqual(("spell.cast", "battlefield", predicate),
                                 (node.event, node.active_zone, node.event_condition))
                self.assertIsNone(node.target_schema)
                payment, = node.effects
                self.assertEqual(("offer_optional_mana_payment", "$controller", cost),
                                 (payment["op"], payment["player"], payment["cost"]["GENERIC"]))
                self.assertEqual([event_spell_copy_effect()], payment["effects"])
                self.assertNotIn(rules.CAST_CREATURE_SET_COPY_CAPABILITY, node.capability_closure)
                for dependency in (EVENT_SPELL_COPY_CAPABILITY, "effect.choice.optional_fixed_mana_payment"):
                    self.assertIn(dependency, node.capability_dependencies)
                    self.assert_shared_capability_required(card.oracle_id, dependency, withdraw=withdraw)
                bound, registry = register_card(self.db, self.registry, card.name)
                self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                self.assertEqual("capability_closed", bound["trust_basis"])
                program, = registry.programs_for_oracle(card.oracle_id)
                self.assertEqual(predicate, program.event_condition)
                self.assertEqual([payment], list(program.effects))
                for text in (card.oracle_text.replace("copy that spell", "copy that spell twice"),
                             card.oracle_text.replace(f"{{{cost}}}", "{X}"),
                             card.oracle_text.replace("instant or sorcery", "instant and sorcery"),
                             card.oracle_text.replace("multicolored", "exactly two-colored").replace(
                                 "targets only this creature", "targets this creature twice"),
                             card.oracle_text + " Draw a card."):
                    self.assertNotEqual("exact", compile_record(replace(card, oracle_text=text)).status, text)

    def test_cloven_casting_copies_the_chosen_modes_and_only_the_changed_legal_target(self):
        game = self.session(707101101)
        source = self.add(game.engine, self.casting)
        spell = self.add(game.engine, "Kolaghan's Command", zone="hand")
        private = self.add(game.engine, "Giant Growth", zone="hand", ref="private-green-trick")
        first = self.add(game.engine, "Sol Ring", seat="B", ref="first-ring")
        second = self.add(game.engine, "Sol Ring", seat="C", ref="second-ring")
        lands = self._lands(game, "A", "Mountain", "Swamp", "Plains", "Plains")
        scenario.prepare_checkpoint(self, game, source, spell)
        life = game.state.players["D"].life
        action = self.action(game, "A", spell)
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": action["id"], "modes": ["mode_3", "mode_4"], "targets": [first.ref, "D"], "pay": "auto",
        })
        game = self._offer(game, source, private)
        self._pay(game, lands, 1)
        copied = self._copy(game, source, [second.ref, "D"], illegal=["B", "D"])
        self.assertEqual(["mode_3", "mode_4"], copied.modes)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[second.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[first.object_id].zone)
        self.assertEqual(life - 2, game.state.players["D"].life)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[first.object_id].zone)
        self.assertEqual(life - 4, game.state.players["D"].life)
        self._reload(game)

    def test_golem_counts_distinct_targets_once_and_allows_the_same_or_new_targets(self):
        for index, change in enumerate((False, True)):
            with self.subTest(change=change):
                game = self.session(707101110 + index)
                source = self.add(game.engine, self.golem)
                bear = self.add(game.engine, "Grizzly Bears")
                other = self.add(game.engine, "Grizzly Bears", seat="B", ref="other-bear")
                spell = self.add(game.engine, "Martial Glory", zone="hand")
                private = self.add(game.engine, "Giant Growth", zone="hand", ref="private-trick")
                lands = self._lands(game, "A", "Mountain", "Plains", "Plains", "Plains")
                scenario.prepare_checkpoint(self, game, source, spell)
                original = [source.ref, source.ref]
                self.cast_for(game, "A", spell, original)
                game = self._offer(game, source, private)
                self._pay(game, lands, 2)
                self._copy(game, source, [bear.ref, other.ref] if change else original, illegal=["A", other.ref])
                self.assertEqual(original, game.state.stack[0].targets)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(5 if change else 8, game.engine._numeric_stat(source.object_id, "power"))
                self.assertEqual(6 if change else 9, game.engine._numeric_stat(source.object_id, "toughness"))
                self.assertEqual(5 if change else 2, game.engine._numeric_stat(bear.object_id, "power"))
                self.assertEqual(5 if change else 2, game.engine._numeric_stat(other.object_id, "toughness"))
                self._reload(game)

    def test_paid_copy_survives_countered_original_and_removed_source(self):
        for index, name in enumerate((self.casting, self.golem)):
            with self.subTest(name=name):
                game = self.session(707101120 + index)
                source = self.add(game.engine, name)
                bear = self.add(game.engine, "Grizzly Bears")
                other = self.add(game.engine, "Grizzly Bears", seat="C", ref="other-bear")
                spell = self.add(game.engine, "Giant Growth" if index else "Martial Glory", zone="hand")
                counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
                destroy = self.add(game.engine, "Disenchant", seat="B", zone="hand")
                private = self.add(game.engine, "Unsummon", zone="hand", ref="private-blue-trick")
                lands = self._lands(game, "A", "Forest" if index else "Mountain", "Plains", "Plains")
                self._lands(game, "B", "Island", "Island", "Plains", "Plains")
                scenario.prepare_checkpoint(self, game, source, spell, counter, destroy)
                self.cast_for(game, "A", spell, [source.ref] if index else [other.ref, bear.ref])
                original, = (item for item in game.state.stack if item.kind == "spell")
                self.cast_for(game, "B", counter, [original.ref])
                self.cast_for(game, "B", destroy, [source.ref])
                game = self._offer(game, source, private)
                for card in (source, spell):
                    self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                self._pay(game, lands, index + 1)
                self._copy(game, source, [bear.ref] if index else [bear.ref, other.ref])
                self.assertEqual(1, len(game.state.stack))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(5, game.engine._numeric_stat(bear.object_id, "power"))
                self.assertEqual(5, game.engine._numeric_stat((bear if index else other).object_id, "toughness"))
                self._reload(game)

    def test_multicolored_sorcery_copies_once_without_recasting_or_target_selection(self):
        game = self.session(707101130)
        source = self.add(game.engine, self.casting)
        spell = self.add(game.engine, "Supreme Verdict", zone="hand")
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        private = self.add(game.engine, "Unsummon", zone="hand", ref="private-bounce")
        lands = self._lands(game, "A", "Island", "Plains", "Plains", "Plains", "Plains")
        scenario.prepare_checkpoint(self, game, source, spell)
        self.cast_for(game, "A", spell)
        game = self._offer(game, source, private)
        self._pay(game, lands, 1)
        self._copy(game, source, [])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.assertEqual("spell", game.state.stack[-1].kind)
        self.assertIsNone(self.resolve(game))
        self._reload(game)

    def test_declined_and_unaffordable_offers_leave_only_the_original(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        for index, name in enumerate((self.casting, self.golem)):
            for short in (False, True):
                with self.subTest(name=name, short=short):
                    game = self.session(707101140 + 2 * index + int(short))
                    source = self.add(game.engine, name)
                    bear = self.add(game.engine, "Grizzly Bears")
                    spell = self.add(game.engine, "Martial Glory", zone="hand")
                    private = self.add(game.engine, "Unsummon", zone="hand", ref="unrelated-card")
                    fee = index + 1
                    lands = self._lands(game, "A", "Mountain", "Plains", *(["Plains"] * (fee - int(short))))
                    scenario.prepare_checkpoint(self, game, source, spell)
                    target = source if index else bear
                    self.cast_for(game, "A", spell, [target.ref, target.ref])
                    game = self._offer(game, source, private)
                    if short:
                        assert_rejected_action_preserves_state_hash(
                            self, game, "pilot:A", {"action_id": "choose", "pay": True},
                        )
                    self._pay(game, lands, fee, accept=False)
                    self.assertEqual(["spell"], [item.kind for item in game.state.stack])
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(5, game.engine._numeric_stat(target.object_id, "power"))
                    self._reload(game)

    def test_cast_permanents_ignore_monocolored_spells_and_targeting_auras(self):
        for index, (name, rejected, mana) in enumerate((
            (self.casting, "Unsummon", ["Mountain"] + ["Island"] * 7),
            (self.golem, "Holy Strength", ["Plains"] * 4),
        )):
            with self.subTest(name=name):
                game = self.session(707101150 + index)
                source = self.add(game.engine, name, zone="hand")
                spell = self.add(game.engine, rejected, zone="hand")
                bear = self.add(game.engine, "Grizzly Bears")
                self._lands(game, "A", *mana)
                scenario.prepare_checkpoint(self, game, source, spell)
                self.cast_for(game, "A", source)
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[source.object_id]
                self.assertEqual("battlefield", current.zone)
                self.cast_for(game, "A", spell, [current.ref if index else bear.ref])
                self.assertEqual(0, self.trigger_count(game, source))
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield" if index else "hand",
                                 game.state.cards[(spell if index else bear).object_id].zone)
                self._reload(game)

    def test_wrong_caster_multicolored_permanent_other_target_and_second_target_do_not_trigger(self):
        cases = (
            (self.casting, "B", "Martial Glory", ("Mountain", "Plains"), ("bear", "bear")),
            (self.casting, "A", "Mendicant Core, Guidelight", ("Island", "Plains"), ()),
            (self.golem, "B", "Giant Growth", ("Forest",), ("source",)),
            (self.golem, "A", "Giant Growth", ("Forest",), ("bear",)),
            (self.golem, "A", "Martial Glory", ("Mountain", "Plains"), ("source", "bear")),
        )
        for index, (name, actor, spell_name, mana, slots) in enumerate(cases):
            with self.subTest(name=name, actor=actor, spell=spell_name):
                game = self.session(707101160 + index)
                source = self.add(game.engine, name)
                bear = self.add(game.engine, "Grizzly Bears")
                spell = self.add(game.engine, spell_name, seat=actor, zone="hand")
                self._lands(game, actor, *mana)
                scenario.prepare_checkpoint(self, game, source, spell, active=actor, actor=actor)
                self.cast_for(game, actor, spell, [source.ref if slot == "source" else bear.ref for slot in slots])
                self.assertEqual(0, self.trigger_count(game, source))
                self.assertIsNone(self.resolve(game))
                self._reload(game)
