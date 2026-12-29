"""One opponent graveyard target becomes a paid spell permission for one turn."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
import unittest

from common import ROOT, packet_without_decision_capability
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.preflight import card_semantic_status
from quorune.record import authoritative_state_hash
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from scripts.build_test_database import build_fixture_database


class EntryExileSpellTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='entry-spell.sqlite3',
        sources=(
            'bound-effect-program-cards.json',
            'static-incarnation-prevention-cards.json',
            'entry-exile-spell-grant-cards.json',
        ),
        deck_name='Entry',
    )

    def test_entry_exiles_only_opposing_spell_pays_colorless_and_exiles_again(self):
        game = self.session(807163)
        source = self.add(game.engine, "Dire Fleet Daredevil", zone="hand")
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="graveyard")
        own = self.add(game.engine, "Lightning Bolt", seat="A", zone="graveyard", ref="own-bolt")
        for card in (source, bolt, own):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"R": 1, "C": 2})
        self.cast(game, "A", source)
        self.until(game, lambda state: state.state.pending_decision is not None
                   and state.state.pending_decision.kind == "semantic.target")
        denied = game.act("pilot:A", {"action_id": "choose", "targets": [own.ref]})
        self.assertFalse(denied.ok)
        self.target(game, "A", [bolt.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[bolt.object_id].zone)
        game = self.replay(game, load=True)
        life = game.state.players["C"].life
        self.cast_for(game, "A", game.state.cards[bolt.object_id], ["C"])
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life - 3, game.state.players["C"].life)
        self.assertEqual("exile", game.state.cards[bolt.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[own.object_id].zone)
        self.replay(game, load=True)


_ACTIVATED_GRANT_FIXTURE = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [{
        "oracle_id": "f589e5ee-399c-4613-b7a2-9ab2866cc830",
        "name": "Nita, Forum Conciliator",
        "mana_cost": "{1}{W}{B}",
        "type_line": "Legendary Creature — Human Advisor",
        "oracle_text": (
            "Whenever you cast a spell you don't own, put a +1/+1 counter on each creature you control.\n"
            "{2}, Sacrifice another creature: Exile target instant or sorcery card from an opponent's graveyard. "
            "You may cast it this turn, and mana of any type can be spent to cast that spell. "
            "If that spell would be put into a graveyard, exile it instead. Activate only as a sorcery."
        ),
        "power": "2", "toughness": "3", "loyalty": None, "defense": None,
        "layout": "normal", "released_at": "2026-04-24",
        "colors": ["B", "W"], "color_identity": ["B", "W"], "keywords": [], "produced_mana": [],
        "legalities": {
            "alchemy": "legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
            "duel": "legal", "future": "legal", "gladiator": "legal", "historic": "legal",
            "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
            "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal", "pioneer": "legal",
            "predh": "not_legal", "premodern": "not_legal", "standard": "legal", "standardbrawl": "legal",
            "timeless": "legal", "tlr": "legal", "vintage": "legal",
        },
        "faces": [], "cmc": 3.0,
    }],
    "rulings": [
        {
            "oracle_id": "f589e5ee-399c-4613-b7a2-9ab2866cc830",
            "published_at": "2026-03-20", "source": "wotc",
            "comment": (
                "Nita's first ability resolves before the spell that caused it to trigger. It resolves even if "
                "that spell is countered or otherwise leaves the stack."
            ),
        },
        {
            "oracle_id": "f589e5ee-399c-4613-b7a2-9ab2866cc830",
            "published_at": "2026-03-20", "source": "wotc",
            "comment": (
                "You pay all costs and follow all timing rules for spells cast this way. For example, if the "
                "exiled card is a sorcery, you may cast it only during your main phase while the stack is empty."
            ),
        },
    ],
}


class ActivatedExileSpellTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests" / "fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        support = [shared[name] for name in (
            "Plains", "Swamp", "Wastes", "Island", "Lightning Bolt", "Divination", "Counterspell", "Ornithopter",
        )]
        fixture = folder / "activated-grant.json"
        fixture.write_text(json.dumps({
            **_ACTIVATED_GRANT_FIXTURE, "cards": [*_ACTIVATED_GRANT_FIXTURE["cards"], *support],
        }), encoding="utf-8")
        path = folder / "activated-grant.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", fixture], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Opponent graveyard activation")

    def test_targeted_spell_grant_requires_an_original_opposing_card_and_a_matching_price(self):
        from capability_registry_support import assert_program_authority
        from quorune.rules.opponents_graveyards_exile_cast import CAPABILITY, TARGET_CAPABILITY
        from test_controller_creature_keyword_absence import register_card

        card = self.db.lookup("Nita, Forum Conciliator")
        report, semantics = register_card(self.db, self.registry, card.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        activation, = (p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == "activate")
        denied = assert_program_authority(
            self, self.registry, card, activation, TARGET_CAPABILITY,
            independent=(CAPABILITY, "casting.permission.source_graveyard_exile", "zone.linked_exile_return.fixed"),
        )
        self.assertEqual([True, False], [n.exact for n in denied.faces[0].nodes])
        self.assertIn("activation.selected_zone_change.fixed", activation.capability_dependencies)
        effect, = activation.effects
        result = bind_semantic_program_runtime(
            replace(activation, cost_schema=None), capability_registry=self.registry, profile="commander_review",
        )
        self.assertFalse(result["strict"], result)
        self.assertTrue(result["blockers"])
        # Malformed effect payloads are rejected before the binder can return a report.
        for field, value in (("exile_on_graveyard", False), ("card", "$target.1")):
            changed = replace(activation, effects=({**effect, field: value},))
            with self.subTest(field=field), self.assertRaisesRegex(
                ValueError, "Targeted exile cast changed its single spell or replacement",
            ):
                bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")

    def test_both_printed_abilities_bind_and_unrepresented_conditions_stay_residual(self):
        game = self.session(807170)
        source = self.add(game.engine, "Nita, Forum Conciliator")
        card = self.db.lookup(source.printed_name, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        face, = ir.faces
        self.assertCountEqual(["spell.cast", "activate"], [node.event for node in face.nodes])
        for node in face.nodes:
            self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
        trigger, = (node for node in face.nodes if node.event == "spell.cast")
        self.assertIn({"field": "controller", "op": "eq", "value": "$source.controller"},
                      trigger.event_condition["all"])
        self.assertIn({"field": "owner", "op": "ne", "value": "$source.controller"}, trigger.event_condition["all"])
        self.assert_closed(game, source)
        status = card_semantic_status(card, game.engine.semantics, db=self.db,
                                      capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("fully_playable", status["status"], status["unresolved"])
        programs = game.engine.semantics.programs_for_oracle(card.oracle_id)
        activation, = (program for program in programs if program.event == "activate")
        from quorune.rules.opponents_graveyards_exile_cast import CAPABILITY, TARGET_CAPABILITY

        required = TARGET_CAPABILITY
        self.assertNotIn(CAPABILITY, activation.capability_dependencies)
        self.assertNotIn("zone.linked_exile_return.fixed", activation.capability_dependencies)
        self.assertIn(required, activation.capability_dependencies)
        remaining = tuple(cap for cap in activation.capability_dependencies if cap != required)
        changed = replace(activation, capability_dependencies=remaining,
                          capability_closure=self.registry.closure(remaining, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + required, binding["blockers"])
        for original, unsupported in (
            ("you don't own", "you didn't own as the turn began"),
            ("this turn, and mana", "during your next upkeep, and mana"),
            ("exile it instead", "shuffle it into its owner's library instead"),
        ):
            changed = replace(card, oracle_text=card.oracle_text.replace(original, unsupported))
            self.assertTrue(compile_oracle_card(changed, capability_registry=self.registry,
                                               capability_profile="commander_review").material_residuals, unsupported)

    def action_ids(self, game):
        self.priority(game, "A")
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return {row["id"] for row in rows}

    def grant(self, game, target, *, check_costs=False):
        source = self.add(game.engine, "Nita, Forum Conciliator", zone="hand")
        sacrifice = self.add(game.engine, "Grizzly Bears", ref="sacrifice")
        survivor = self.add(game.engine, "Grizzly Bears", ref="survivor")
        opponent = self.add(game.engine, "Grizzly Bears", seat="C", ref="opponent")
        lands = [self.add(game.engine, name, ref=f"payment-{i}")
                 for i, name in enumerate(("Plains", "Swamp", *("Wastes",) * 6))]
        if check_costs:
            own = self.add(game.engine, "Lightning Bolt", zone="graveyard", ref="own-bolt")
            creature = self.add(game.engine, "Grizzly Bears", seat="C", zone="graveyard", ref="wrong-type")
        scenario.prepare_checkpoint(self, game, source, target)
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        source = game.state.cards[source.object_id]
        self.assertEqual("battlefield", source.zone)
        self.assertEqual(3, sum(game.state.cards[land.object_id].tapped for land in lands))
        activate, = (action for action in self.action_ids(game) if action.startswith("activate:" + source.ref + ":"))
        command = {"action_id": activate, "cost_objects": [sacrifice.ref], "targets": [target.ref], "pay": "auto"}
        if check_costs:
            assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
            for invalid in (source, opponent, lands[0]):
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
                    {**command, "cost_objects": [invalid.ref]})
            for invalid in (own, creature):
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
                    {**command, "targets": [invalid.ref]})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        ability, = game.state.stack
        self.assertEqual(("activated_ability", source.object_id), (ability.kind, ability.source_object_id))
        self.assertEqual("graveyard", game.state.cards[sacrifice.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.assertEqual(5, sum(game.state.cards[land.object_id].tapped for land in lands))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[target.object_id].zone)
        self.assertIn("cast:" + game.state.cards[target.object_id].ref, self.action_ids(game))
        return source, survivor, opponent, lands, activate

    def assert_counters(self, game, subjects, expected):
        self.assertEqual(expected, [game.state.cards[card.object_id].counters.get("+1/+1", 0) for card in subjects])

    def test_borrowed_instant_puts_the_trigger_above_it_and_countering_the_spell_preserves_the_trigger(self):
        for countered in (False, True):
            with self.subTest(countered=countered):
                game = self.session(807171 + countered)
                bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="graveyard")
                hidden = self.add(game.engine, "Generic Bound Growth", seat="D", zone="hand", ref="private-pump")
                if countered:
                    answer = self.add(game.engine, "Counterspell", seat="C", zone="hand")
                    for i in range(2):
                        self.add(game.engine, "Island", seat="C", ref=f"response-{i}")
                source, survivor, opponent, lands, _ = self.grant(game, bolt)
                game = self.replay(game, load=True)
                spell = game.state.cards[bolt.object_id]
                action = self.action(game, "A", spell)
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
                    "action_id": action["id"], "targets": ["D"], "pay": "manual", "payment": {},
                })
                self.cast_for(game, "A", spell, ["D"])
                self.assertEqual(6, sum(game.state.cards[land.object_id].tapped for land in lands))
                original, trigger = game.state.stack
                self.assertEqual(("A", "B", bolt.object_id), (
                    original.controller, game.state.cards[bolt.object_id].owner, original.card_object_id))
                self.assertEqual(("triggered_ability", "A", source.object_id),
                                 (trigger.kind, trigger.controller, trigger.source_object_id))
                group = (source, survivor, opponent)
                self.assert_counters(game, group, [0, 0, 0])
                if countered:
                    self.cast_for(game, "C", answer, [original.ref])
                    self.resolve_top(game)
                    self.assertEqual("exile", game.state.cards[bolt.object_id].zone)
                    self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
                    self.assert_counters(game, group, [0, 0, 0])
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assert_counters(game, group, [1, 1, 0])
                self.assertEqual(40, game.state.players["D"].life)
                self.assertEqual([] if countered else [original.ref], [item.ref for item in game.state.stack])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(40 if countered else 37, game.state.players["D"].life)
                current = game.state.cards[bolt.object_id]
                self.assertEqual("exile", current.zone)
                self.assertNotIn("cast:" + current.ref, self.action_ids(game))
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
                    {"action_id": "cast:" + current.ref, "targets": ["D"], "pay": "auto"})
                restored = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))
                for seat in "ABCD":
                    packet = json.dumps(packet_without_decision_capability(restored.packet("pilot:" + seat, full=True)))
                    self.assertEqual(seat == "D", hidden.ref in packet)

    def test_sacrifice_and_both_sorcery_timing_checks_with_an_owned_cast_control(self):
        game = self.session(807173)
        draw = self.add(game.engine, "Divination", seat="B", zone="graveyard")
        other = self.add(game.engine, "Lightning Bolt", seat="B", zone="graveyard")
        owned = self.add(game.engine, "Ornithopter", zone="hand")
        source, survivor, opponent, lands, activate = self.grant(game, draw, check_costs=True)
        cast = "cast:" + game.state.cards[draw.object_id].ref
        self.assertIn(activate, self.action_ids(game))
        self.assertNotIn("cast:" + other.ref, self.action_ids(game))
        self.cast_for(game, "A", owned)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual([owned.object_id], [item.card_object_id for item in game.state.stack])
        offers = self.action_ids(game)
        self.assertNotIn(activate, offers)
        self.assertNotIn(cast, offers)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": activate, "pay": "auto", "targets": [other.ref], "cost_objects": [survivor.ref],
        })
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": cast, "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        subjects = (source, survivor, owned, opponent)
        self.assert_counters(game, subjects, [0, 0, 0, 0])
        before = len(game.state.players["A"].zones["hand"])
        self.cast_for(game, "A", draw)
        self.assertTrue(all(game.state.cards[land.object_id].tapped for land in lands))
        self.assertEqual(1, self.trigger_count(game, source))
        self.resolve_top(game)
        self.assert_counters(game, subjects, [1, 1, 1, 0])
        self.assertEqual(before, len(game.state.players["A"].zones["hand"]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 2, len(game.state.players["A"].zones["hand"]))
        self.assertEqual("exile", game.state.cards[draw.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
        self.replay(game, load=True)

    def test_declined_instant_stays_exiled_and_expires_even_with_mana_available(self):
        game = self.session(807174)
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="graveyard")
        other = self.add(game.engine, "Divination", seat="C", zone="graveyard")
        source, survivor, opponent, lands, activate = self.grant(game, bolt)
        self.assertIn(activate, self.action_ids(game))
        self.until(game, lambda s: s.state.active_player == "B" and s.state.step == "upkeep")
        game = self.replay(game, load=True)
        cast = "cast:" + game.state.cards[bolt.object_id].ref
        offers = self.action_ids(game)
        self.assertNotIn(cast, offers)
        self.assertNotIn(activate, offers)
        self.assertEqual(3, sum(not game.state.cards[land.object_id].tapped for land in lands))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": activate, "pay": "auto", "targets": [other.ref], "cost_objects": [survivor.ref],
        })
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
            {"action_id": cast, "targets": ["D"], "pay": "auto"})
        self.assertEqual("exile", game.state.cards[bolt.object_id].zone)
        self.assert_counters(game, (source, survivor, opponent), [0, 0, 0])
        self.replay(game, load=True)
