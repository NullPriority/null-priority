"""Individual death-or-exile triggers retain departure controller and power."""
import json
import tempfile
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
import scenario_protocol_fixture as scenario
from card_setup_support import compile_exact_card_and_programs
from compiler_contract_fixture import assert_demoted_capability_blocks_card
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import finish_bound_native_database, native_database_setup
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.compiler.program_generation import generated_programs
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, read_capability_registry_document
from scripts.build_test_database import build_fixture_database

TEXT=('Vigilance, menace\nWhenever another creature you control dies or is put into exile, put a +1/+1 counter on Syr Vondam and you gain 1 life.\n'
      'When Syr Vondam dies or is put into exile while its power is 4 or greater, destroy up to one target nonland permanent.')

class DeathOrExileTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,cost,cmc,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{924000+i:012d}',
                'name':name,'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,
                'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Syr Vondam, Sunstar Exemplar','Legendary Creature — Human Knight','{W}{B}',2,TEXT,'2','2')
        source.update(oracle_id='9e597063-c077-4236-a9e4-b0721b24677f',colors=['B','W'],color_identity=['B','W'],keywords=['Vigilance','Menace'])
        cards.extend((source,row(1,'Departure Destroy','Instant','{1}',1,'Destroy target creature.'),
            row(2,'Departure Exile','Instant','{1}',1,'Exile target creature.'),row(3,'Departure Artifact','Artifact','{1}',1)))
        fixture=folder/'death-exile.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'death-exile.sqlite3';build_fixture_database([fixture],database)
        finish_bound_native_database(cls, database, deck_name='Death or exile')

    def test_original_two_departure_abilities_are_separate(self):
        record=self.db.lookup('Syr Vondam, Sunstar Exemplar',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.death_or_exile.native_other_creature_death_or_exile',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)
        with patch('quorune.compiler.death_or_exile.native_self_power_death_or_exile',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_other_controlled_creature_death_and_exile_each_trigger_once(self):
        for exile in (False,True):
            with self.subTest(exile=exile):
                game=self.session(924001+exile);source=self.add(game.engine,'Syr Vondam, Sunstar Exemplar')
                victim=self.add(game.engine,'Generic Bound Body');removal=self.add(game.engine,'Departure Exile' if exile else 'Departure Destroy',zone='hand')
                hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='departure-private')
                self.assert_closed(game,source);self.assert_closed(game,removal);self.prepare(game,mana={'C':1});self.checkpoint(game)
                life=game.state.players['A'].life;self.cast(game,'A',removal,[victim.ref]);self.assertIsNone(self.resolve(game))
                self.assertEqual('exile' if exile else 'graveyard',game.state.cards[victim.object_id].zone)
                self.assertEqual(1,game.state.cards[source.object_id].counters['+1/+1']);self.assertEqual(life+1,game.state.players['A'].life)
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
                    self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.replay(game,load=True)

    def test_source_departure_power_four_announces_optional_nonland_target(self):
        game=self.session(924003);source=self.add(game.engine,'Syr Vondam, Sunstar Exemplar');source.counters['+1/+1']=2
        target=self.add(game.engine,'Departure Artifact',seat='B');land=self.add(game.engine,'Generic Bound Plains',seat='C')
        removal=self.add(game.engine,'Departure Exile',zone='hand');self.assert_closed(game,source);self.assert_closed(game,removal)
        self.prepare(game,mana={'C':1});self.checkpoint(game);self.cast(game,'A',removal,[source.ref])
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        schema=game.packet('pilot:A',full=True)['decision']['ctx']['target_schema'];group,=schema['groups']
        self.assertIn(target.ref,group['legal_refs']);self.assertNotIn(land.ref,group['legal_refs'])
        game=self.replay(game,load=True);self.target(game,'A',[target.ref]);self.assertIsNone(self.resolve(game))
        self.assertEqual('exile',game.state.cards[source.object_id].zone);self.assertEqual('graveyard',game.state.cards[target.object_id].zone)
        self.replay(game,load=True)


class ArtifactDepartureTests(InheritedNativeFixture, unittest.TestCase):
    """CR 603.10a and 700.7. One pre-move observer can see itself and other departing artifacts."""

    source_name = "Psychomancer"
    oracle_id = "589b742c-fee5-413a-a56c-4d4ffaf0f73d"
    printed = (
        "Flying\nHarbinger of Despair — Whenever this creature or another nontoken artifact you control "
        "is put into a graveyard from the battlefield or is put into exile from the battlefield, "
        "target opponent loses 1 life and you gain 1 life."
    )
    setUpClass = native_database_setup(
        filename="artifact-departure.sqlite3", deck_name="Artifact departure observers",
        sources=("graveyard-exile-replacement-cards.json", "activation-restriction-material-cards.json",
                 "activation-paid-result-slot-cards.json", "creature-attacks-or-blocks-damage-cards.json",
                 "granted-death-return-cards.json", "fixed-public-zone-move-cards.json",
                 "life-gain-prohibition-cards.json", "life-total-prohibition-cards.json",
                 "veil-color-spell-protection-cards.json", "entry-copy-cards.json"),
    )

    def scene(self, seed, *, seat="A"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.source_name, seat=seat, ref="observer")
        self.assertEqual(self.oracle_id, source.oracle_id)
        self.assert_closed(game, source)
        return game, source

    def start(self, game, *spells):
        scenario.prepare_checkpoint(self, game, *spells, mana={color: 8 for color in "CWUBRG"})

    def life(self, game):
        return tuple(game.state.players[seat].life for seat in "ABCD")

    def announce(self, game, actor, target):
        decision = game.state.pending_decision
        self.assertEqual(("semantic.target", [actor]), (decision.kind, decision.actors))
        ref = decision.payload_by_actor[actor]["stack"]
        item, = (entry for entry in game.state.stack if entry.ref == ref)
        self.assertEqual(("permanent.leave", actor, []), (item.context["event"], item.controller, item.targets))
        view = game.packet("pilot:" + actor, full=True)["decision"]["ctx"]["target_schema"]
        group, = view["groups"]
        self.assertIn(target, group["legal_refs"])
        self.assertNotIn(actor, group["legal_refs"])
        self.target(game, actor, [target])
        placed, = (entry for entry in game.state.stack if entry.ref == ref)
        self.assertEqual([target], placed.targets)
        return placed

    def one_drain(self, game, source, original, destination):
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self.assertEqual(1, self.trigger_count(game, source))
        item = self.announce(game, "A", "C")
        self.assertEqual((source.object_id, original, destination),
                         (item.source_object_id, item.context["card_object_identity"], item.context["to"]))
        self.assertEqual((40, 40, 40, 40), self.life(game))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((41, 40, 39, 40), self.life(game))
        self.replay(game, load=True)

    def test_printed_flying_and_labelled_departure_bind_with_strict_owners(self):
        card = self.db.by_oracle_id(self.oracle_id)
        self.assertEqual((self.source_name, self.printed, "Artifact Creature — Necron Wizard", "{1}{B}", "1", "1"),
                         (card.name, card.oracle_text, card.type_line, card.mana_cost, card.power, card.toughness))
        self.assertEqual({"Flying", "Harbinger of Despair"}, set(card.keywords))
        self.assertFalse(card.faces)
        self.assertFalse(self.db.rulings(card))
        ir, programs = compile_exact_card_and_programs(
            self, card, registry=self.registry, compile_fn=compile_oracle_card, programs_fn=generated_programs,
            trust_level="trusted", include_residuals_msg=True,
        )
        self.assertFalse(ir.material_residuals)
        flying, departure = ir.faces[0].nodes
        self.assertEqual(("Flying", self.printed.split("\n", 1)[1]), (flying.text, departure.text))
        self.assertEqual((7, len(self.printed)), (departure.span.start, departure.span.end))
        self.assertIn("combat.block.flying", flying.capability_dependencies)
        self.assertEqual(("permanent.leave", "battlefield"), (departure.event, departure.active_zone))
        self.assertIn("current_ability_fragment_required", departure.runtime_coverage)
        self.assertNotIn("one_or_more_event_batch", departure.runtime_coverage)
        self.assertEqual([{"op": "drain_opponent", "amount": 1, "target": "$target.0"}], list(departure.effects))
        self.assertEqual({"categories": ["player"], "zones": ["player"], "player_relation": "opponent", "count": 1},
                         departure.target_schema)
        self.assertTrue({"trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
                         "target.revalidate_resolution", "life.change.effect"} <= set(departure.capability_dependencies))
        self.assertCountEqual(["static:front:n1", "trigger:front:n2"], [program.ability_id for program in programs])
        self.assertTrue(all(program.trust_level == "trusted" for program in programs))
        game = self.session(603700700)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.source_name, zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 1, "B": 1})
        self.assertCountEqual(["static:front:n1", "trigger:front:n2"],
                              [p.ability_id for p in game.engine.semantics.programs_for_oracle(source.oracle_id)])
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.replay(game, load=True)

    def test_nearby_departure_clauses_and_withdrawn_capabilities_fail_closed(self):
        from test_qualified_zone_event_queries import query_record
        from quorune.trigger_discovery import semantic_event_condition_matches

        card = self.db.by_oracle_id(self.oracle_id)
        original = query_record(self.printed.split(" — ", 1)[1])
        self.assertEqual("exact", compile_oracle_card(original, capability_registry=self.registry).status)
        cases = {
            "origin": ("a graveyard from the battlefield", "a graveyard from anywhere"),
            "exile": ("exile from the battlefield", "exile from a graveyard"),
            "owner": ("artifact you control", "artifact you own"),
            "tail": ("gain 1 life.", "gain 1 life and rewrite history."),
        }
        checked = set()
        for case, (before, after) in cases.items():
            changed = replace(original, oracle_text=original.oracle_text.replace(before, after))
            self.assertNotEqual(original.oracle_text, changed.oracle_text)
            self.assertTrue(compile_oracle_card(changed, capability_registry=self.registry).material_residuals, case)
            checked.add(case)
        self.assertEqual({"origin", "exile", "owner", "tail"}, checked)
        # Check the persisted predicate separately from event dispatch. Moving the same card
        # a second time, or reusing a reference for a fresh incarnation, cannot repeat the hit.
        game, source = self.scene(603700704)
        trigger, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if p.event == "permanent.leave")
        context = {"from": "battlefield", "to": "exile", "card": source.ref, "previous_controller": "A",
                   "card_object_identity": source.logical_object_id, "types": ["artifact"], "token": False}
        self.assertTrue(semantic_event_condition_matches(
            game.engine, trigger.event_condition, source=source, context=context,
        ))
        for change in ({"from": "hand", "to": "graveyard"}, {"from": "library", "to": "graveyard"},
                       {"from": "graveyard"}, {"from": "exile", "to": "command"},
                       {"card_object_identity": "different-incarnation"}, {"card": "unrelated"}):
            self.assertFalse(semantic_event_condition_matches(
                game.engine, trigger.event_condition, source=source, context={**context, **change},
            ), change)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for cap in ("combat.block.flying", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
                    "trigger.effect.fixed_event", "target.revalidate_resolution", "life.change.effect"):
            assert_demoted_capability_blocks_card(
                self, deepcopy(raw), card, cap, lambda: CapabilityRegistry, lambda: compile_oracle_card,
            )

    def test_flying_attack_rejects_ground_and_accepts_reach_or_flying_and_can_block(self):
        exercised = set()
        for index, guard in enumerate(("Giant Spider", "Healer's Hawk")):
            game, source = self.scene(603700701 + index)
            source.acquired_control_turn_count = -1
            ground = self.add(game.engine, "Grizzly Bears", seat="B")
            legal = self.add(game.engine, guard, seat="B")
            scenario.prepare_checkpoint(self, game)
            self.attack(game, [(source, "B")])
            self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
            blocks = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
            self.assertNotIn(source.ref, blocks.get(ground.ref, []))
            self.assertIn(source.ref, blocks[legal.ref])
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:B", {"action_id": "block", "blocks": {ground.ref: source.ref}},
            )
            scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {legal.ref: source.ref}})
            self.replay(game, load=True)
            exercised.add(guard)
        self.assertEqual({"Giant Spider", "Healer's Hawk"}, exercised)
        defense, source = self.scene(603700703, seat="B")
        attackers = [self.add(defense.engine, name) for name in ("Grizzly Bears", "Healer's Hawk")]
        for attacker in attackers:
            attacker.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, defense)
        self.attack(defense, [(card, "B") for card in attackers])
        self.until(defense, lambda s: s.state.pending_decision.kind == "combat.blockers")
        blocks = defense.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertCountEqual([card.ref for card in attackers], blocks[source.ref])
        scenario.accepted_action(self, defense.act, "pilot:B", {"action_id": "block", "blocks": {source.ref: attackers[1].ref}})
        self.replay(defense, load=True)

    def test_source_death_exile_blink_and_type_change_keep_previous_identity(self):
        exercised = set()
        for index, (case, removal) in enumerate((("death", "Murder"), ("exile", "Fixed Public Exile"),
                                                ("blink", "Cloudshift"), ("type", "Naturalize"))):
            game, source = self.scene(603700710 + index)
            spell = self.add(game.engine, removal, zone="hand")
            aura = self.add(game.engine, "One with the Stars", zone="hand") if case == "type" else None
            original = source.logical_object_id
            self.start(game, spell)
            if aura is not None:
                self.cast(game, "A", aura, [source.ref])
                self.assertIsNone(self.resolve(game))
                types = game.engine._effective_type_parts(game.state.cards[source.object_id])[0]
                self.assertFalse({"creature", "artifact"}.intersection(types))
                self.assertIn("enchantment", types)
            self.cast(game, "A", spell, [] if case == "exile" else [source.ref])
            destination = "exile" if case in {"exile", "blink"} else "graveyard"
            self.one_drain(game, source, original, destination)
            live = game.state.cards[source.object_id]
            self.assertNotEqual(original, live.logical_object_id)
            self.assertEqual("battlefield" if case == "blink" else destination, live.zone)
            exercised.add(case)
        self.assertEqual({"death", "exile", "blink", "type"}, exercised)

    def test_token_copy_triggers_for_itself_but_never_as_another_token(self):
        game, source = self.scene(603700720)
        copy = self.add(game.engine, "Cackling Counterpart", zone="hand")
        destroy = self.add(game.engine, "Murder", zone="hand")
        self.start(game, copy, destroy)
        self.cast(game, "A", copy, [source.ref])
        self.assertIsNone(self.resolve(game))
        duplicate, = (c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield")
        original = duplicate.logical_object_id
        self.cast(game, "A", destroy, [duplicate.ref])
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self.assertEqual(0, self.trigger_count(game, source))
        only, = game.state.stack
        self.assertEqual((duplicate.object_id, original, True),
                         (only.source_object_id, only.context["card_object_identity"], only.context["token"]))
        self.assertEqual("outside", game.state.cards[duplicate.object_id].zone)
        game = self.replay(game, load=True)
        self.announce(game, "A", "B")
        self.assertIsNone(self.resolve(game))
        self.assertEqual((41, 39, 40, 40), self.life(game))
        self.replay(game, load=True)

        # A physical Clone copying a different artifact is still a nontoken permanent.
        copied, observer = self.scene(603700721)
        subject = self.add(copied.engine, "Memnite", ref="copy-this-creature")
        clone = self.add(copied.engine, "Clone", zone="hand")
        remove = self.add(copied.engine, "Naturalize", zone="hand")
        self.start(copied, clone, remove)
        self.cast(copied, "A", clone)
        self.assertEqual("replacement.order", self.resolve(copied).kind)
        offers = copied.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        choice, = (row["id"] for row in offers if subject.ref in row["id"] and not row["id"].startswith("decline:"))
        scenario.accepted_action(self, copied.act, "pilot:A", {"action_id": "choose", "replacement": choice})
        self.assertIsNone(self.resolve(copied))
        current = copied.state.cards[clone.object_id]
        self.assertFalse(current.is_token)
        self.assertIn("artifact", copied.engine._effective_type_parts(current)[0])
        incarnation = current.logical_object_id
        self.cast(copied, "A", remove, [current.ref])
        self.one_drain(copied, observer, incarnation, "graveyard")

    def test_other_artifacts_use_last_controller_type_and_actual_destination(self):
        cases = {
            # Case, permanent, owner's seat, spell, actual destination, qualifies.
            "ordinary": ("Sol Ring", "A", "Naturalize", "graveyard", True),
            "replaced": ("Sol Ring", "A", "Naturalize", "exile", True),
            "blink": ("Memnite", "A", "Cloudshift", "exile", True),
            "borrowed": ("Memnite", "B", "Murder", "graveyard", True),
            "lent": ("Memnite", "B", "Murder", "graveyard", False),
            "acquired-type": ("Grizzly Bears", "A", "Naturalize", "graveyard", True),
            "lost-type": ("Memnite", "A", "Naturalize", "graveyard", False),
            "foreign": ("Sol Ring", "B", "Naturalize", "graveyard", False),
            "creature": ("Grizzly Bears", "A", "Murder", "graveyard", False),
            "bounce": ("Memnite", "A", "Unsummon", "hand", False),
            "library": ("Memnite", "A", "Owner Library Move Fixture", "library", False),
            "phase": ("Memnite", "A", "Reality Ripple", "battlefield", False),
            "graveyard": ("Sol Ring", "A", "Public Grave Exile", "exile", False),
        }
        exercised = set()
        for index, (case, (name, owner, removal, destination, qualifies)) in enumerate(cases.items()):
            with self.subTest(case=case):
                game, source = self.scene(603700730 + index, seat="B" if case == "lent" else "A")
                victim = self.add(game.engine, name, seat=owner, zone="graveyard" if case == "graveyard" else "battlefield")
                original = victim.logical_object_id
                spell = self.add(game.engine, removal, zone="hand")
                if case == "replaced":
                    self.assert_closed(game, self.add(game.engine, "Rest in Peace"))
                change = {"borrowed": "Act of Treason", "lent": "Act of Treason", "lost-type": "One with the Stars"}
                setup = self.add(game.engine, change[case], zone="hand") if case in change else None
                coating = self.add(game.engine, "Liquimetal Coating") if case == "acquired-type" else None
                self.start(game, spell)
                if setup:
                    self.cast(game, "A", setup, [victim.ref])
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("A", game.state.cards[victim.object_id].controller)
                if coating:
                    offer, = (row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                              if row["id"].startswith(f"activate:{coating.ref}:"))
                    scenario.accepted_action(self, game.act, "pilot:A",
                                             {"action_id": offer["id"], "targets": [victim.ref], "pay": "auto"})
                    self.assertIsNone(self.resolve(game))
                if case in {"acquired-type", "lost-type"}:
                    types = game.engine._effective_type_parts(game.state.cards[victim.object_id])[0]
                    self.assertEqual(case == "acquired-type", "artifact" in types)
                self.cast(game, "A", spell, [victim.ref])
                if qualifies:
                    self.one_drain(game, source, original, destination)
                else:
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual((40, 40, 40, 40), self.life(game))
                    self.assertFalse(self.trigger_count(game, source))
                    self.replay(game, load=True)
                current = game.state.cards[victim.object_id]
                self.assertEqual("battlefield" if case == "blink" else destination, current.zone)
                if case == "phase":
                    self.assertTrue(current.phased_out)
                exercised.add(case)
        self.assertEqual({"ordinary", "replaced", "blink", "borrowed", "lent", "acquired-type", "lost-type",
                          "foreign", "creature", "bounce", "library", "phase", "graveyard"}, exercised)

        # A sacrifice paid as a cost and redirected into exile is one qualifying departure.
        paid, source = self.scene(603700744)
        artifact = self.add(paid.engine, "Memnite")
        rites = self.add(paid.engine, "Village Rites", zone="hand")
        redirect = self.add(paid.engine, "Rest in Peace")
        self.start(paid, rites, redirect)
        incarnation = artifact.logical_object_id
        actions = paid.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"] == "cast:" + rites.ref)
        self.assertIn(artifact.ref, str(offer["cost_options"]))
        scenario.accepted_action(self, paid.act, "pilot:A",
                                 {"action_id": offer["id"], "sacrifice_cards": [artifact.ref], "pay": "auto"})
        self.assertEqual("exile", paid.state.cards[artifact.object_id].zone)
        self.one_drain(paid, source, incarnation, "exile")

    def test_simultaneous_departures_order_independent_targets_and_preserve_lki(self):
        game, source = self.scene(603700750)
        other = self.add(game.engine, self.source_name, ref="opposing-observer", seat="B")
        ring = self.add(game.engine, "Sol Ring")
        self.add(game.engine, "Grizzly Bears")
        self.add(game.engine, "Memnite", seat="C")
        wipe = self.add(game.engine, "Akroma's Vengeance", zone="hand")
        original = {card.ref: card.logical_object_id for card in (source, other, ring)}
        self.start(game, wipe)
        self.cast(game, "A", wipe)
        self.assertEqual("trigger.order", self.resolve(game).kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        refs = [row["id"] for row in game.state.pending_decision.payload_by_actor["A"]["triggers"]]
        self.assertEqual(2, len(refs))
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": "order", "triggers": [refs[0], refs[0]]},
        )
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": refs[::-1]})
        self.assertEqual([refs[1], refs[0]], [item.ref for item in game.state.stack if item.controller == "A"])
        self.assertEqual(["A", "A", "B"], [item.controller for item in game.state.stack])
        self.assertTrue(all(game.state.cards[c.object_id].zone == "graveyard" for c in (source, other, ring)))
        expected = {("A", source.ref): "B", ("A", ring.ref): "C", ("B", other.ref): "D"}
        choices = {}
        for _ in range(3):
            decision = game.state.pending_decision
            self.assertEqual("semantic.target", decision.kind)
            actor, = decision.actors
            ref = decision.payload_by_actor[actor]["stack"]
            item, = (item for item in game.state.stack if item.ref == ref)
            subject = item.context["card"]
            self.assertEqual(original[subject], item.context["card_object_identity"])
            self.assertEqual(actor, item.context["previous_controller"])
            self.assertEqual(source.object_id if actor == "A" else other.object_id, item.source_object_id)
            chosen = expected[actor, subject]
            placed = self.announce(game, actor, chosen)
            choices[actor, subject] = placed.targets[0]
        self.assertEqual(expected, choices)
        self.assertEqual("priority", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        self.assertEqual((40, 40, 40, 40), self.life(game))
        self.resolve_top(game)
        self.assertEqual((40, 41, 40, 39), self.life(game))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((42, 40, 39, 39), self.life(game))
        self.replay(game, load=True)

    def test_borrowed_source_and_lost_ability_use_predeparture_observers(self):
        exercised = set()
        for index, case in enumerate(("borrowed", "blank", "departed")):
            game, source = self.scene(603700760 + index, seat="B")
            change = self.add(game.engine, "Turn to Frog" if case == "blank" else "Act of Treason", zone="hand")
            victim = self.add(game.engine, "Sol Ring") if case == "departed" else source
            remove = self.add(game.engine, "Naturalize" if case == "departed" else "Murder", zone="hand")
            bounce = self.add(game.engine, "Unsummon", zone="hand") if case == "departed" else None
            original = victim.logical_object_id
            self.start(game, change, remove)
            self.cast(game, "A", change, [source.ref])
            self.assertIsNone(self.resolve(game))
            self.assertEqual("B" if case == "blank" else "A", game.state.cards[source.object_id].controller)
            self.cast(game, "A", remove, [victim.ref])
            if case == "blank":
                self.assertIsNone(self.resolve(game))
                self.assertEqual((40, 40, 40, 40), self.life(game))
            else:
                self.assertEqual("semantic.target", self.resolve(game).kind)
                item = self.announce(game, "A", "D")
                self.assertEqual(("A", original), (item.context["previous_controller"], item.context["card_object_identity"]))
                if bounce:
                    self.cast(game, "A", bounce, [source.ref])
                    self.resolve_top(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual((41, 40, 40, 39), self.life(game))
            self.assertIn(source.object_id, game.state.players["B"].zones["hand" if bounce else "graveyard"])
            self.replay(game, load=True)
            exercised.add(case)
        self.assertEqual({"borrowed", "blank", "departed"}, exercised)

    def test_mandatory_opponent_announcement_rejects_invalid_answers_and_revalidates(self):
        game, source = self.scene(603700770)
        ring = self.add(game.engine, "Sol Ring")
        destroy = self.add(game.engine, "Naturalize", zone="hand")
        veil = self.add(game.engine, "Veil of Summer", seat="C", zone="hand", ref="private-response")
        shield = self.add(game.engine, "True Believer", seat="B")
        game.state.players["C"].mana_pool["G"] = 1
        self.start(game, destroy, shield, veil)
        self.cast(game, "A", destroy, [ring.ref])
        self.assertEqual("semantic.target", self.resolve(game).kind)
        group, = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["groups"]
        self.assertCountEqual(["C", "D"], group["legal_refs"])
        for principal in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
            self.assertNotIn(veil.ref, json.dumps(game.packet(principal, full=True)))
        self.assertIsNone(game.packet("pilot:C", full=True)["decision"])
        rejected = set()
        for case, seat, targets in (("foreign", "D", ["C"]), ("missing", "A", []), ("self", "A", ["A"]),
                                    ("shroud", "A", ["B"]), ("duplicate", "A", ["C", "C"]),
                                    ("extra", "A", ["C", "D"]), ("object", "A", [source.ref])):
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:" + seat, {"action_id": "choose", "targets": targets},
            )
            rejected.add(case)
        self.assertEqual({"foreign", "missing", "self", "shroud", "duplicate", "extra", "object"}, rejected)
        game = self.replay(game, load=True)
        self.announce(game, "A", "C")
        self.assertEqual("priority", game.state.pending_decision.kind)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": "choose", "targets": ["D"]})
        self.cast(game, "C", veil)
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertEqual(["C"], game.state.stack[-1].targets)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(any(event.code == "target.illegal" for event in game.state.events))
        self.assertEqual((40, 40, 40, 40), self.life(game))
        self.replay(game, load=True)

        closed, source = self.scene(603700771)
        for seat in "BCD":
            self.add(closed.engine, "True Believer", seat=seat, ref="protected-" + seat)
        kill = self.add(closed.engine, "Murder", zone="hand")
        self.start(closed, kill)
        self.cast(closed, "A", kill, [source.ref])
        self.assertIsNone(self.resolve(closed))
        self.assertFalse(closed.state.stack)
        self.assertEqual((40, 40, 40, 40), self.life(closed))
        self.assertTrue(any(event.code == "stack.trigger.removed" for event in closed.state.events))
        self.replay(closed, load=True)

        from quorune.rules.variant_spec import Variant, VariantSpec

        team, source = self.scene(603700772)
        order = tuple(team.state.turn_order)
        variant = VariantSpec.resolve(Variant.TEAM_VS_TEAM, order,
                                      teams=tuple("blue" if seat == "B" else "red" for seat in order))
        team.state.config.multiplayer = variant
        team.state.influence_snapshot = variant.turn_start(order).influence
        ring = self.add(team.engine, "Sol Ring")
        destroy = self.add(team.engine, "Naturalize", zone="hand")
        self.start(team, destroy)
        self.cast(team, "A", destroy, [ring.ref])
        self.assertEqual("semantic.target", self.resolve(team).kind)
        schema = team.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        self.assertEqual(["B"], schema["legal_refs"])
        assert_rejected_action_preserves_state_hash(self, team, "pilot:A", {"action_id": "choose", "targets": ["C"]})
        self.announce(team, "A", "B")
        self.assertIsNone(self.resolve(team))
        self.assertEqual((41, 39, 40, 40), self.life(team))
        self.replay(team, load=True)

    def test_fixed_loss_and_gain_respect_independent_prohibitions_and_replay(self):
        totals = {}
        for index, blocker in enumerate((None, "Giant Cindermaw", "Platinum Emperion")):
            game, source = self.scene(603700780 + index)
            if blocker:
                self.assert_closed(game, self.add(game.engine, blocker, seat="B"))
            destroy = self.add(game.engine, "Murder", zone="hand")
            self.start(game, destroy)
            self.cast(game, "A", destroy, [source.ref])
            self.assertEqual("semantic.target", self.resolve(game).kind)
            self.announce(game, "A", "B")
            self.assertIsNone(self.resolve(game))
            result, = (event.details for event in game.state.events
                       if event.code == "effect.life" and event.details.get("gained_by") == "A")
            self.assertEqual(("B", 1), (result["player"], result["requested_amount"]))
            self.assertEqual(0 if blocker == "Giant Cindermaw" else 1, result["gained_amount"])
            self.assertEqual(0 if blocker == "Platinum Emperion" else -1, result["delta"])
            self.assertFalse(any(event.code == "effect.damage" for event in game.state.events))
            totals[blocker] = self.life(game)
            self.replay(game, load=True)
        self.assertEqual({None: (41, 39, 40, 40), "Giant Cindermaw": (40, 39, 40, 40),
                          "Platinum Emperion": (41, 40, 40, 40)}, totals)
