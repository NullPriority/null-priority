"""CR608.2h: exact token quantity syntax using existing public amount producers."""
import scenario_protocol_fixture as scenario_fixture
from dataclasses import replace
from unittest.mock import patch
from fixture_db_support import write_fixture_card_subset
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
import unittest
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from test_qualified_zone_event_queries import query_record


PROCESSOR = "Phyrexian Processor"
PROCESSOR_ID = "36c800cb-b1ca-4432-ad3c-4d8b90337f4c"
PROCESSOR_TEXT = (
    "As this artifact enters, pay any amount of life.\n"
    "{4}, {T}: Create an X/X black Phyrexian Minion creature token, "
    "where X is the life paid as this artifact entered."
)
LINKED_PAYMENT = "artifact.etb_pay_any_life_linked_token_factory"
MINION = "Phyrexian Minion Token"
COUNTED_POWERSTONE = "Counted Powerstone Witness"


class NumberOfTokenCompilerTests(unittest.TestCase):
    def _compile_payment(self, text, *, registry=True):
        card = replace(
            query_record(text), name=PROCESSOR, oracle_id=PROCESSOR_ID, type_line="Artifact",
            power=None, toughness=None, colors=(), color_identity=(), mana_cost="{4}", mana_value=4,
        )
        return compile_oracle_card(
            card, capability_registry=load_default_capability_registry() if registry else None,
            capability_profile="commander_review",
        )

    def test_processor_original_and_spans(self):
        ir = self._compile_payment(PROCESSOR_TEXT)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        entry, activation = ir.faces[0].nodes
        self.assertEqual(("static_ability", "zone.change", "all"),
                         (entry.kind, entry.event, entry.active_zone))
        self.assertEqual("replacement.zone.entry-linked-life.v1", entry.handlers[0]["handler_id"])
        self.assertFalse(entry.effects)
        self.assertEqual(("activated_ability", "activate", "battlefield"),
                         (activation.kind, activation.event, activation.active_zone))
        self.assertIs(activation.cost["tap_source"], True)
        self.assertEqual(4, activation.cost["mana"]["GENERIC"])
        self.assertEqual(({"op": "create_token", "controller": "$controller",
                           "quantity": 1, "linked_entry_life": 1},), activation.effects)
        for line, node in enumerate((entry, activation), start=1):
            self.assertEqual(line, node.span.line)
            self.assertEqual(PROCESSOR_TEXT.splitlines()[line - 1], PROCESSOR_TEXT[node.span.start:node.span.end])
            self.assertIn(LINKED_PAYMENT, node.capability_dependencies)
            self.assertNotIn("sa-18", node.template_id)

    def test_processor_changed_text_and_withdrawal(self):
        for text in (
            *PROCESSOR_TEXT.splitlines(), PROCESSOR_TEXT.replace("As this", "When this"),
            PROCESSOR_TEXT.replace("any amount of", "three"), PROCESSOR_TEXT.replace("{4}", "{3}"),
            PROCESSOR_TEXT.replace("Minion", "Construct"), PROCESSOR_TEXT.replace("X/X", "X/1"),
            PROCESSOR_TEXT.replace("black", "green"), PROCESSOR_TEXT + "\nDraw a card.",
        ):
            with self.subTest(text=text):
                self.assertNotEqual("exact", self._compile_payment(text).status)
        self.assertNotEqual("exact", self._compile_payment(PROCESSOR_TEXT, registry=False).status)
        with patch("quorune.compiler.entry_pay_life_counters.linked_life_nodes", return_value=None):
            self.assertNotEqual("exact", self._compile_payment(PROCESSOR_TEXT).status)


    def test_omitting_number_of_normalization_is_killed(self):
        from unittest.mock import patch
        from quorune.compiler import scalar_effect_amounts as owner
        original=owner.re.fullmatch
        def omit(pattern,string,*args,**kwargs):
            return None if isinstance(pattern,str) and pattern.startswith('Create a number of ') else original(pattern,string,*args,**kwargs)
        text="Whenever this creature attacks, create a number of 1/1 white Rabbit creature tokens equal to this creature's power."
        def witness():
            ir=compile_oracle_card(query_record(text),capability_registry=load_default_capability_registry(),capability_profile='commander_review')
            self.assertEqual('exact',ir.status,ir.material_residuals)
        witness()
        with patch.object(owner.re,'fullmatch',side_effect=omit),self.assertRaises(AssertionError):witness()
    def test_source_power_counter_and_public_count_keep_fixed_token_definition(self):
        for text in ("Whenever this creature attacks, create a number of 1/1 white Rabbit creature tokens equal to this creature's power.",
                'When this creature dies, create a number of tapped Treasure tokens equal to its power.',
                'When this creature dies, create a number of 1/1 colorless Robot artifact creature tokens equal to the number of +1/+1 counters on this creature.',
                'Create a number of 1/1 green Saproling creature tokens equal to the number of lands you control.'):
            with self.subTest(text=text):
                ir=compile_oracle_card(replace(query_record(text),type_line='Creature — Rabbit' if text.startswith(('When','Whenever')) else 'Sorcery'),capability_registry=load_default_capability_registry(),capability_profile='commander_review')
                self.assertEqual('exact',ir.status,ir.material_residuals)
                effects=ir.faces[0].nodes[0].effects;self.assertEqual(1,len(effects))
                self.assertEqual('create_token',effects[0]['op']);self.assertIsInstance(effects[0]['quantity'],dict)

    def test_unsupported_linked_and_unknown_quantities_stay_residual(self):
        for text in ('Create a number of 1/1 green Saproling creature tokens equal to the remembered number.',
                'Create a number of Treasure tokens equal to the amount of excess damage dealt this way.',
                'Create a number of 1/1 green Saproling creature tokens equal to the result of the die roll.'):
            ir=compile_oracle_card(replace(query_record(text),type_line='Sorcery'),capability_registry=load_default_capability_registry(),capability_profile='commander_review')
            self.assertNotEqual('exact',ir.status)


import json,tempfile
from pathlib import Path
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database


class NumberOfTokenNativeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'number-of-tokens.sqlite3'
        fixtures = ROOT / "tests/fixtures"
        support = {
            "pinned-ci-backfill-part-01-cards.json": {PROCESSOR},
            "hand-entry-expansion-cards.json": {"Thran Temporal Gateway"},
            "fixed-qualified-stack-copy-cards.json": {
                "Rings of Brighthearth", "Counterspell", "Stifle", "Vedalken Orrery",
            },
            "all-kind-counter-cards.json": {"Glorious Anthem"},
            "qualified-return-cost-cards.json": {"Ghostly Flicker"},
            "activation-view-equivalence-cards.json": {"Steal Artifact"},
            "static-land-animation-cards.json": {"Sculpting Steel"},
            "life-total-prohibition-cards.json": {"Platinum Emperion"},
            "announced-x-activation-cards.json": {"Burst of Energy"},
        }
        inputs = [fixtures / "bound-effect-program-cards.json", fixtures / "number-of-token-cards.json"]
        inputs.extend(write_fixture_card_subset(fixtures, path.parent, name, names)
                      for name, names in support.items())
        stock = json.loads(inputs[0].read_bytes())
        base = next(row for row in stock["cards"] if row["name"] == "Generic Bound Body")
        modifier = {
            **base, "oracle_id": "00000000-0000-4000-8000-000000012245", "name": "Midnight Ledger",
            "type_line": "Enchantment", "power": None, "toughness": None,
            "oracle_text": "If an opponent would lose life during your turn, that player loses twice that much life instead.",
        }
        counted_powerstone = {
            **base,
            "oracle_id": "00000000-0000-4000-8000-000000012246",
            "name": COUNTED_POWERSTONE,
            "mana_cost": "{2}{W}",
            "mana_value": 3,
            "colors": ["W"],
            "color_identity": ["W"],
            "oracle_text": "When this creature enters, create a tapped Powerstone token for each other creature you control.",
        }
        ledger = path.parent / "payment-modifier.json"
        ledger.write_text(json.dumps({**stock, "cards": [modifier, counted_powerstone], "rulings": []}), encoding="utf-8")
        build_fixture_database([*inputs, ledger], path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Scalar token quantities',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),DeckEntry('Generic Bound Plains',20)],['Isamaru, Hound of Konda'])

    def tokens(self,s,name):return [c for c in s.state.cards.values() if c.zone=='battlefield' and c.is_token and c.printed_name==name]

    def test_public_count_powerstone_keeps_typed_quantity_and_restricted_token(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.fixed_token_production import POWERSTONE_TOKEN_CHARACTERISTICS
        from quorune.oracle_ir import generated_programs
        from quorune.query_effect_amount_model import PUBLIC_QUERY_AMOUNT_KIND

        profile = "commander_review"
        record = self.db.lookup(COUNTED_POWERSTONE, fuzzy=False)
        program, = generated_programs(self.db, record, capability_registry=self.registry, capability_profile=profile)
        effect, = program.effects
        amount = effect["quantity"]
        self.assertEqual(PUBLIC_QUERY_AMOUNT_KIND, amount["kind"])
        token_profile = POWERSTONE_TOKEN_CHARACTERISTICS["activated_ability_profile"]
        self.assertEqual(token_profile, effect["characteristics"]["activated_ability_profile"])
        binding = bind_semantic_program_runtime(program, capability_registry=self.registry, profile=profile)
        self.assertTrue(binding["strict"], binding["blockers"])

        for invalid in (
            {**effect, "quantity": {**amount, "coefficient": 0}},
            {**effect, "characteristics": {**effect["characteristics"], "activated_ability_profile": "tap_any_color_v1"}},
        ):
            with self.subTest(invalid=invalid):
                forged = replace(program, effects=(invalid,))
                denied = bind_semantic_program_runtime(forged, capability_registry=self.registry, profile=profile)
                self.assertFalse(denied["strict"])
                self.assertTrue(any(blocker.startswith("runtime_typed_result_amount:invalid:") for blocker in denied["blockers"]))

        invalid_bound = {**effect, "quantity": {**amount, "quantity": {**amount["quantity"], "maximum": -1}}}
        with self.assertRaisesRegex(ValueError, "Live battlefield quantity fields are incomplete or unknown"):
            bind_semantic_program_runtime(
                replace(program, effects=(invalid_bound,)), capability_registry=self.registry, profile=profile,
            )

        game = self.session(608200408)
        source = self.add(game.engine, COUNTED_POWERSTONE, zone="hand")
        self.add(game.engine, "Generic Bound Body", seat="A", ref="stone-count-ally-1")
        self.add(game.engine, "Generic Bound Body", seat="A", ref="stone-count-ally-2")
        self.add(game.engine, "Generic Bound Body", seat="B", ref="stone-count-opponent")
        scenario_fixture.prepare_checkpoint(self, game, source, mana={"W": 1, "C": 2})
        self.cast(game, "A", source, [])
        self.assertIsNone(self.resolve(game))
        self.assertIsNone(self.resolve(game))
        self.assertEqual([("A", True)] * 2, [(card.controller, card.tapped) for card in self.tokens(game, "Powerstone Token")])
        self.replay(game, load=True)

    def _rionya_copies_from_committed_casts(self, seed):
        from quorune.haste import has_effective_haste

        game = self.session(seed)
        source = self.add(game.engine, "Rionya, Fire Dancer")
        model = self.add(game.engine, "Generic Bound Body", ref="rionya-original-model")
        instant = self.add(game.engine, "Giant Growth", zone="hand")
        sorcery = self.add(game.engine, "Divination", zone="hand")
        scenario_fixture.prepare_checkpoint(self, game, source, mana={"G": 1, "U": 1, "C": 2})
        self.cast(game, "A", instant, [model.ref])
        self.assertIsNone(self.resolve(game))
        self.cast(game, "A", sorcery)
        self.assertIsNone(self.resolve(game))
        self.target(game, "A", [model.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        copies = self.tokens(game, "Generic Bound Body")
        self.assertEqual(3, len(copies))
        self.assertEqual(3, len({card.logical_object_id for card in copies}))
        self.assertTrue(all(has_effective_haste(game.engine, card) for card in copies))
        self.assertTrue(all(game.engine._numeric_stat(card.object_id, "power") == 2 for card in copies))
        return game, copies

    def test_rionya_uses_both_spell_types_copies_printed_values_and_exiles_the_created_group(self):
        # 603.3d, 608.2h and 707.2: choose the original creature and count
        # the two committed casts, then copy its unmodified base values.
        game, copies = self._rionya_copies_from_committed_casts(608200409)
        self.until(game, lambda state: state.state.step == "end_step" and bool(state.state.stack))
        event_start = len(game.state.events)
        self.assertIsNone(self.resolve(game))
        expected = {(card.ref, "token", "exile") for card in copies}
        ceased = {
            (row["object"], row["kind"], row["zone"])
            for event in game.state.events[event_start:] if event.code == "state.objects_ceased"
            for row in event.details["objects"]
        }
        self.assertEqual(expected, ceased)
        self.assertTrue(all(game.state.cards[card.object_id].zone == "outside" for card in copies))
        self.replay(game, load=True)

    def test_rionya_kills_omitted_committed_casts_mutation(self):
        from unittest.mock import patch

        self._rionya_copies_from_committed_casts(608200410)
        with patch("_quorune_rules_native.native_controller_instant_sorcery_cast_count", return_value=0), self.assertRaises(AssertionError):
            self._rionya_copies_from_committed_casts(608200411)

    def test_actual_hydra_death_uses_immediate_last_known_power_and_tapped_treasures(self):
        s=self.session(608200301)
        source=self.add(s.engine,'Goldvein Hydra');source.counters['+1/+1']=2
        growth=self.add(s.engine,'Giant Growth',zone='hand')
        kill=self.add(s.engine,'Murder',seat='B',zone='hand')
        self.add(s.engine,'Parallel Lives')
        self.assert_closed(s,source);self.assert_closed(s,growth);self.assert_closed(s,kill)
        s.state.players['B'].mana_pool.update({'B':2,'C':1});self.prepare(s,mana={'G':1});self.checkpoint(s)
        self.cast(s,'A',growth,[source.ref]);self.assertIsNone(self.resolve(s))
        self.assertEqual(5,s.engine._numeric_stat(source.object_id,'power'))
        self.cast(s,'B',kill,[source.ref]);self.resolve_top(s)
        self.assertEqual('graveyard',s.state.cards[source.object_id].zone)
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        tokens=self.tokens(s,'Treasure Token');self.assertEqual(10,len(tokens))
        self.assertTrue(all(c.tapped for c in tokens));self.replay(s,load=True)

    def test_actual_rabbit_attack_reads_current_power_after_response_and_replays(self):
        s=self.session(608200302)
        source=self.add(s.engine,'Jacked Rabbit');source.counters['+1/+1']=2;source.acquired_control_turn_count=-1
        response=self.add(s.engine,'Giant Growth',zone='hand')
        self.add(s.engine,'Forest')
        self.assert_closed(s,source);self.assert_closed(s,response)
        self.prepare(s,mana={});self.checkpoint(s);self.attack(s,[(source,'B')])
        self.priority(s,'A');rows=s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        mana=next(row for row in rows if row.get('mana_ability') and 'forest' in row['id'])
        self.assertTrue(s.act('pilot:A',{'action_id':mana['id'],'pay':'auto'}).ok)
        self.cast(s,'A',response,[source.ref]);self.resolve_top(s)
        expected=s.engine._numeric_stat(source.object_id,'power')
        before=authoritative_state_hash(s.state);wrong=next(seat for seat in 'ABCD' if 'pilot:'+seat not in s.pending_principals())
        self.assertFalse(s.act('pilot:'+wrong,{'action_id':'pass'}).ok);self.assertEqual(before,authoritative_state_hash(s.state))
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual(expected,len(self.tokens(s,'Rabbit Token')));self.replay(s,load=True)

    def test_actual_mouser_death_retains_doubled_counters_before_zone_reset(self):
        s=self.session(608200303)
        source=self.add(s.engine,'Big Mother Mouser');source.counters['+1/+1']=2;source.acquired_control_turn_count=-1
        kill=self.add(s.engine,'Murder',seat='B',zone='hand')
        lands=[self.add(s.engine,'Swamp',seat='B',ref='mouser-kill-land-'+str(i)) for i in range(3)]
        self.assert_closed(s,source);self.assert_closed(s,kill)
        self.prepare(s,mana={});self.checkpoint(s);self.attack(s,[(source,'B')])
        self.assertIsNone(self.resolve(s));self.assertEqual(4,s.state.cards[source.object_id].counters['+1/+1'])
        self.priority(s,'B')
        for land in lands:
            actions=s.packet('pilot:B',full=True)['decision']['ctx']['legal']['actions']
            mana=next(row for row in actions if row.get('mana_ability') and land.ref in row['id'])
            self.assertTrue(s.act('pilot:B',{'action_id':mana['id'],'pay':'auto'}).ok)
        self.cast(s,'B',kill,[source.ref]);self.resolve_top(s)
        self.assertEqual({},s.state.cards[source.object_id].counters)
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual(4,len(self.tokens(s,'Robot Token')));self.replay(s,load=True)

    def test_actual_ouroboroid_uses_one_source_value_and_the_current_creatures(self):
        for index, scenario in enumerate(("current", "departed", "phased", "negative")):
            with self.subTest(scenario=scenario):
                s = self.session(608200350 + index)
                source = self.add(s.engine, "Ouroboroid", ref="combat-count-source")
                source.owner = "D"
                ally = self.add(s.engine, "Grizzly Bears", ref="combat-count-friendly")
                rival = self.add(s.engine, "Grizzly Bears", seat="C", ref="combat-count-opposing")
                land = self.add(s.engine, "Forest", ref="combat-count-land")
                growth = self.add(s.engine, "Giant Growth", zone="hand", ref="combat-count-boost")
                self.assert_closed(s, source)
                self.assert_closed(s, growth)
                if scenario == "current":
                    scales = self.add(s.engine, "Hardened Scales", ref="combat-count-replacement")
                    self.assert_closed(s, scales)
                else:
                    answer_name = {"departed": "Unsummon", "phased": "Reality Ripple",
                                   "negative": "Disfigure"}[scenario]
                    answer = self.add(s.engine, answer_name, seat="B", zone="hand", ref="combat-count-response")
                    self.add(s.engine, "Swamp" if scenario == "negative" else "Island",
                             seat="B", ref="combat-count-response-mana")
                    if scenario == "phased":
                        self.add(s.engine, "Island", seat="B", ref="combat-count-response-extra")
                    self.assert_closed(s, answer)
                scenario_fixture.prepare_checkpoint(self, s, active="A")
                self.until(s, lambda game: game.state.step == "beginning_combat")
                queued, = [item for item in s.state.stack if item.source_object_id == source.object_id]
                self.assertEqual(("A", []), (queued.controller, queued.targets))
                before = authoritative_state_hash(s.state)
                actor, = s.pending_principals()
                rejected = s.act(actor, {"action_id": "choose", "targets": [rival.ref]})
                self.assertFalse(rejected.ok, rejected.summary)
                self.assertEqual(before, authoritative_state_hash(s.state))

                if scenario != "negative":
                    self.cast(s, "A", growth, [source.ref])
                    self.resolve_top(s)
                    self.assertEqual(4, s.engine._numeric_stat(source.object_id, "power"))
                if scenario != "current":
                    self.cast(s, "B", answer, [source.ref])
                    self.resolve_top(s)
                if scenario == "departed":
                    self.assertEqual("hand", s.state.cards[source.object_id].zone)
                elif scenario == "phased":
                    self.assertTrue(s.state.cards[source.object_id].phased_out)
                elif scenario == "negative":
                    self.assertEqual(-1, s.engine._numeric_stat(source.object_id, "power"))

                s = self.replay(s, load=True)
                self.assertIsNone(self.resolve(s))
                amount = {"current": 5, "departed": 4, "phased": 4, "negative": 0}[scenario]
                self.assertEqual(amount, s.state.cards[ally.object_id].counters.get("+1/+1", 0))
                self.assertEqual(0, s.state.cards[rival.object_id].counters.get("+1/+1", 0))
                self.assertEqual(0, s.state.cards[land.object_id].counters.get("+1/+1", 0))
                source_counters = {"current": 5, "departed": 0, "phased": 0, "negative": 0}[scenario]
                self.assertEqual(source_counters, s.state.cards[source.object_id].counters.get("+1/+1", 0))
                self.replay(s, load=True)

    def test_actual_ouroboroid_triggers_only_in_its_controllers_combat(self):
        s = self.session(608200360)
        source = self.add(s.engine, "Ouroboroid")
        scenario_fixture.prepare_checkpoint(self, s, source, actor="B", active="B")
        self.until(s, lambda game: game.state.active_player == "B" and game.state.step == "beginning_combat")
        self.assertFalse(any(item.source_object_id == source.object_id for item in s.state.stack))
        self.assertEqual(0, s.state.cards[source.object_id].counters.get("+1/+1", 0))
        self.replay(s, load=True)

    def _payment_game(self, seed, *, seat="A"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, PROCESSOR, seat=seat, zone="hand", ref="life-artifact")
        self.assert_closed(game, source)
        return game, source

    def _begin_payment(self, game, *, mana=None):
        game.state.players["B"].mana_pool.update({"C": 16, "U": 8, "W": 3})
        self.prepare(game, mana=mana if mana is not None else {"C": 24, "U": 4, "W": 4})
        self.checkpoint(game)

    def _accept(self, game, seat, command):
        return scenario_fixture.accepted_action(self, game.act, "pilot:" + seat, command)

    def _deny(self, game, seat, command):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def _entry_payment(self, game, amount, seat="A", *, copied_from=None):
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", [seat]), (pending.kind, pending.actors))
        options = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["options"]
        prefix = "replacement.zone.entry-linked-life.v1:"
        if copied_from is not None:
            prefix = f"copied-entry:{copied_from.ref}:{prefix}"
        paid = {}
        forms = set()
        for row in options:
            selection = row["id"]
            self.assertTrue(selection.startswith(prefix), selection)
            intrinsic = selection
            if copied_from is not None:
                # The final component binds this intrinsic choice to the selected copy form.
                intrinsic, form = selection.rsplit(":", 1)
                self.assertRegex(form, r"^[0-9a-f]{64}$")
                forms.add(form)
            value = int(intrinsic.rsplit(":", 1)[1])
            self.assertTrue(row["label"].endswith(f": pay life {value}"))
            paid[value] = selection
        if copied_from is not None:
            self.assertEqual(1, len(forms))
        self.assertEqual(set(range(game.state.players[seat].life + 1)), set(paid))
        self.assertEqual(len(options), len(paid))
        return {"action_id": "choose", "replacement": paid[amount]}

    def _enter(self, game, source, amount, seat="A", *, multiplier=1):
        before = game.state.players[seat].life
        self.cast_for(game, seat, source)
        command = self._entry_payment(game, amount, seat)
        self.assertEqual("stack", game.state.cards[source.object_id].zone)
        self.assertEqual(before, game.state.players[seat].life)
        self._accept(game, seat, command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before - amount * multiplier, game.state.players[seat].life)
        self._linked_value(game, source, amount)

    def _linked_value(self, game, source, amount):
        current = game.state.cards[source.object_id]
        self.assertEqual("battlefield", current.zone)
        self.assertEqual({"incarnation": current.logical_object_id, "amount": amount},
                         current.annotations["linked_entry_life"])

    def _offers(self, game, source, seat="A"):
        self.priority(game, seat)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]

    def _activate(self, game, source, seat="A"):
        offer, = self._offers(game, source, seat)
        self.assertFalse(offer.get("mana_ability"))
        before = sum(game.state.players[seat].mana_pool.values())
        self._accept(game, seat, {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(before - 4, sum(game.state.players[seat].mana_pool.values()))
        item, = [row for row in game.state.stack if row.kind == "activated_ability"
                 and row.source_object_id == source.object_id]
        self.assertEqual(seat, item.controller)
        return item

    def _minions(self, game, *sizes, seat="A", boost=0):
        tokens = self.tokens(game, MINION)
        self.assertEqual(len(sizes), len(tokens))
        for card, amount in zip(sorted(tokens, key=lambda row: row.zone_timestamp), sizes, strict=True):
            self.assertEqual((seat, seat), (card.owner, card.controller))
            self.assertTrue(card.is_token)
            copiable = game.engine._copyable_characteristics(card)
            self.assertEqual("Token Creature — Phyrexian Minion", copiable["type_line"])
            self.assertEqual(["B"], copiable["colors"])
            base = amount - boost
            self.assertEqual((base, base), (int(copiable["power"]), int(copiable["toughness"])))
            facts = game.engine._effective_card_data(card)
            self.assertEqual("Creature — Minion Phyrexian", facts["type_line"])
            self.assertEqual(["B"], facts["colors"])
            self.assertEqual((amount, amount), tuple(game.engine._numeric_stat(card.object_id, stat)
                                                     for stat in ("power", "toughness")))

    def test_processor_cast_and_direct_entry(self):
        for direct in (False, True):
            with self.subTest(direct=direct):
                game, source = self._payment_game(119401 + direct)
                if direct:
                    gateway = self.add(game.engine, "Thran Temporal Gateway")
                self._begin_payment(game)
                if direct:
                    self._activate(game, gateway)
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    self.assertNotIn(source.ref, json.dumps(game.packet("pilot:B", full=True)))
                    self._accept(game, "A", {"action_id": "choose", "card": source.ref})
                else:
                    self.cast_for(game, "A", source)
                command = self._entry_payment(game, 6)
                self.assertEqual("hand" if direct else "stack", game.state.cards[source.object_id].zone)
                self.assertEqual(40, game.state.players["A"].life)
                self.assertFalse(any(row.kind == "triggered_ability" for row in game.state.stack))
                self._accept(game, "A", command)
                self.assertIsNone(self.resolve(game))
                self._linked_value(game, source, 6)
                self.assertEqual(34, game.state.players["A"].life)
                self.assertEqual([6], [row.details["amount"] for row in game.state.events if row.code == "life.pay"])
                self.replay(game, load=True)

    def test_processor_controller_and_replacement(self):
        game, source = self._payment_game(119403, seat="B")
        self.add(game.engine, "Vedalken Orrery", seat="B")
        self.add(game.engine, "Midnight Ledger")
        self._begin_payment(game)
        self._enter(game, source, 5, "B", multiplier=2)
        self.assertEqual(40, game.state.players["A"].life)
        paid, = [event for event in game.state.events if event.code == "life.pay"]
        self.assertEqual(("B", 5, 10), (paid.actor, paid.details["amount"], paid.details["life_lost"]))
        self._activate(game, source, "B")
        self.assertIsNone(self.resolve(game))
        self._minions(game, 5, seat="B")
        self.replay(game, load=True)

    def test_processor_countered_or_redirected(self):
        from quorune.replacement_effects import ReplacementClass, ReplacementEffect, SetField
        from quorune.semantic_runtime import zone_replacements

        game, source = self._payment_game(119404)
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        self._begin_payment(game)
        self.cast_for(game, "A", source)
        self.cast_for(game, "B", counter, [game.state.stack[-1].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertNotIn("linked_entry_life", game.state.cards[source.object_id].annotations)
        self.assertEqual(40, game.state.players["A"].life)
        self.assertFalse(any(event.code == "life.pay" for event in game.state.events))
        self._minions(game)
        self.replay(game, load=True)

        game, source = self._payment_game(119405)
        self._begin_payment(game)
        self.cast_for(game, "A", source)
        redirect = ReplacementEffect(
            effect_id="test:exile-instead", source_id="test:redirect", event_kind="zone.change",
            replacement_class=ReplacementClass.OTHER,
            conditions={"object_ref": {"eq": source.ref}, "destination": {"eq": "battlefield"}},
            operations=(SetField("destination", "exile"),),
        )
        collect = zone_replacements.collect_zone_change_replacement_effects

        def with_redirect(host, **kwargs):
            return (*collect(host, **kwargs), redirect)

        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", with_redirect):
            pending = self.resolve(game)
            self.assertIsNotNone(pending)
            if pending is not None:
                self.assertEqual("replacement.order", pending.kind)
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                self.assertIn(redirect.effect_id, {row["id"] for row in options})
                self.assertTrue(any(row["id"].startswith("replacement.zone.entry-linked-life.v1:")
                                    for row in options))
                self._accept(game, "A", {"action_id": "choose", "replacement": redirect.effect_id})
                self.assertIsNone(self.resolve(game))
            card = game.state.cards[source.object_id]
            self.assertEqual("exile", card.zone)
            self.assertNotIn("linked_entry_life", card.annotations)
            self.assertFalse(any(event.code == "life.pay" for event in game.state.events))
            self.assertEqual(40, game.state.players["A"].life)
            self._minions(game)
            self.replay(game, load=True)

        # Even when the player orders payment first, the later redirect prevents entry.
        game, source = self._payment_game(119425)
        self._begin_payment(game)
        self.cast_for(game, "A", source)
        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", with_redirect):
            self.assertEqual("replacement.order", self.resolve(game).kind)
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            select, = [row["id"] for row in options if row["label"] == f"{source.ref}: pay life 6"]
            self._accept(game, "A", {"action_id": "choose", "replacement": select})
            self.assertIsNone(self.resolve(game))
            card = game.state.cards[source.object_id]
            self.assertEqual("exile", card.zone)
            self.assertNotIn("linked_entry_life", card.annotations)
            self.assertFalse(any(event.code == "life.pay" for event in game.state.events))
            self.assertEqual(40, game.state.players["A"].life)
            self._minions(game)
            self.replay(game, load=True)

    def test_processor_zero_and_full(self):
        for amount in (0, 40):
            with self.subTest(amount=amount):
                game, source = self._payment_game(119406 + amount)
                self._begin_payment(game)
                self.cast_for(game, "A", source)
                self._accept(game, "A", self._entry_payment(game, amount))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(40 - amount, game.state.players["A"].life)
                self.assertEqual(amount == 0, "A" in game.state.active_seats())
                if amount == 0:
                    self._linked_value(game, source, 0)
                self.replay(game, load=True)

    def test_processor_life_denial(self):
        from quorune.effect_runtime.life_effects import commit_linked_entry_payment
        from quorune.effect_runtime.life_effects import prepare_linked_entry_payment
        from quorune.errors import GameRuleError

        game, source = self._payment_game(119407)
        pending = prepare_linked_entry_payment(game.engine, "A", 1)
        self.add(game.engine, "Platinum Emperion")
        self._begin_payment(game)
        before = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            prepare_linked_entry_payment(game.engine, "A", 1)
        with self.assertRaises(GameRuleError):
            commit_linked_entry_payment(game.engine, pending, source_ref=source.ref)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertNotIn("linked_entry_life", game.state.cards[source.object_id].annotations)
        self._minions(game)
        self.assertEqual(0, prepare_linked_entry_payment(game.engine, "A", 0).amount)
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self._linked_value(game, source, 0)
        self._minions(game)
        self.assertEqual(40, game.state.players["A"].life)
        self.assertFalse(any(event.code == "life.pay" for event in game.state.events))
        self.replay(game, load=True)

    def test_processor_malformed_amounts(self):
        from quorune.effect_runtime.life_effects import prepare_linked_entry_payment
        from quorune.errors import GameRuleError

        game, source = self._payment_game(119408)
        self._begin_payment(game)
        self.cast_for(game, "A", source)
        command = self._entry_payment(game, 7)
        prefix = command["replacement"].rsplit(":", 1)[0]
        for amount in (True, False, -1, 41, 0.5, None, "07"):
            with self.subTest(amount=amount):
                with self.assertRaises(GameRuleError):
                    prepare_linked_entry_payment(game.engine, "A", amount)
                self._deny(game, "A", {**command, "replacement": f"{prefix}:{amount}"})
        self._accept(game, "A", command)
        self._linked_value(game, source, 7)
        self.assertEqual(33, game.state.players["A"].life)

    def test_processor_two_sources_and_other_payments(self):
        game, first = self._payment_game(119409)
        second = self.add(game.engine, PROCESSOR, zone="hand", ref="second-payment-source")
        third = self.add(game.engine, PROCESSOR, zone="hand", ref="unrelated-payment-source")
        self._begin_payment(game)
        for card, amount in ((first, 3), (second, 6), (third, 2)):
            self._enter(game, card, amount)
        self.assertEqual(29, game.state.players["A"].life)
        for source in (first, second):
            self._activate(game, source)
            self.assertIsNone(self.resolve(game))
        self._minions(game, 3, 6)
        self.replay(game, load=True)

    def test_processor_control_and_blink(self):
        game, source = self._payment_game(119410)
        orrery = self.add(game.engine, "Vedalken Orrery", seat="B")
        theft = self.add(game.engine, "Steal Artifact", seat="B", zone="hand")
        flicker = self.add(game.engine, "Ghostly Flicker", seat="B", zone="hand")
        self._begin_payment(game)
        self._enter(game, source, 4)
        previous = game.state.cards[source.object_id].logical_object_id
        self.cast_for(game, "B", theft, [source.ref])
        self.assertIsNone(self.resolve(game))
        self._linked_value(game, source, 4)
        self.assertFalse(self._offers(game, source, "A"))
        self._activate(game, source, "B")
        self.assertIsNone(self.resolve(game))
        self._minions(game, 4, seat="B")
        self.cast_for(game, "B", flicker, [source.ref, orrery.ref])
        self._accept(game, "B", self._entry_payment(game, 7, "B"))
        self.assertIsNone(self.resolve(game))
        self.assertNotEqual(previous, game.state.cards[source.object_id].logical_object_id)
        self._linked_value(game, source, 7)
        self.assertEqual((36, 33), tuple(game.state.players[seat].life for seat in "AB"))
        offer, = self._offers(game, source, "B")
        before = authoritative_state_hash(game.state)
        current = game.state.cards[source.object_id].annotations["linked_entry_life"]
        # A valid amount from the old permanent cannot pay for this ability.
        game.state.cards[source.object_id].annotations["linked_entry_life"] = {
            "incarnation": previous, "amount": 4,
        }
        self._deny(game, "B", {"action_id": offer["id"], "pay": "auto"})
        game.state.cards[source.object_id].annotations["linked_entry_life"] = current
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertFalse(game.state.stack)
        self._minions(game, 4, seat="B")
        self._activate(game, source, "B")
        self.assertIsNone(self.resolve(game))
        self._minions(game, 4, 7, seat="B")
        self.replay(game, load=True)

    def test_processor_permanent_copy(self):
        game, source = self._payment_game(119411)
        copy = self.add(game.engine, "Sculpting Steel", zone="hand")
        self._begin_payment(game)
        self._enter(game, source, 8)
        self.cast_for(game, "A", copy)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        selected, = (row["id"] for row in options if source.ref in row["id"] and not row["decline"])
        self._accept(game, "A", {"action_id": "choose", "replacement": selected})
        choice = self._entry_payment(game, 2, copied_from=source)
        self.assertIn(f"entry-linked-life.v1:{copy.ref}:", choice["replacement"])
        self._deny(game, "A", {**choice, "replacement": choice["replacement"].rsplit(":", 1)[0]})
        self._accept(game, "A", choice)
        self.assertIsNone(self.resolve(game))
        self._linked_value(game, source, 8)
        self._linked_value(game, copy, 2)
        self.assertEqual(30, game.state.players["A"].life)
        self._activate(game, copy)
        self.assertIsNone(self.resolve(game))
        self._minions(game, 2)
        self.replay(game, load=True)

    def test_processor_cost_and_tap(self):
        game, source = self._payment_game(119412)
        self._begin_payment(game, mana={"C": 7})
        self._enter(game, source, 4)
        self.assertFalse(self._offers(game, source))
        self._deny(game, "A", {"action_id": f"activate:{source.ref}:ab2", "pay": "auto"})

        game, source = self._payment_game(119413)
        untap = self.add(game.engine, "Burst of Energy", zone="hand")
        self._begin_payment(game)
        self._enter(game, source, 4)
        offer, = self._offers(game, source)
        command = {"action_id": offer["id"], "pay": "auto"}
        self._deny(game, "B", command)
        self._activate(game, source)
        self.assertFalse(self._offers(game, source))
        self._deny(game, "A", command)
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", untap, [source.ref])
        self.assertIsNone(self.resolve(game))
        self._activate(game, source)
        self.assertIsNone(self.resolve(game))
        self._minions(game, 4, 4)
        self.assertEqual(36, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_processor_removal_and_reentry(self):
        for blink in (False, True):
            with self.subTest(blink=blink):
                game, source = self._payment_game(119414 + blink)
                if blink:
                    other = self.add(game.engine, "Vedalken Orrery")
                    response = self.add(game.engine, "Ghostly Flicker", zone="hand")
                else:
                    response = self.add(game.engine, "Disenchant", seat="B", zone="hand")
                self._begin_payment(game)
                self._enter(game, source, 3)
                item = self._activate(game, source)
                self.assertEqual(3, item.context["linked_entry_life"])
                if blink:
                    self.cast_for(game, "A", response, [source.ref, other.ref])
                    self._accept(game, "A", self._entry_payment(game, 9))
                    self._linked_value(game, source, 9)
                else:
                    self.cast_for(game, "B", response, [source.ref])
                    self.resolve_top(game)
                    removed = game.state.cards[source.object_id]
                    self.assertEqual("graveyard", removed.zone)
                    self.assertNotIn("linked_entry_life", removed.annotations)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self._minions(game, 3)
                if blink:
                    self._activate(game, source)
                    self.assertIsNone(self.resolve(game))
                    self._minions(game, 3, 9)
                self.replay(game, load=True)

    def test_processor_ability_copy_and_counter(self):
        for copy in (False, True):
            with self.subTest(copy=copy):
                game, source = self._payment_game(119416 + copy)
                if copy:
                    self.add(game.engine, "Rings of Brighthearth")
                counter = self.add(game.engine, "Stifle", seat="B", zone="hand")
                self._begin_payment(game)
                self._enter(game, source, 5)
                ability = self._activate(game, source)
                self.cast_for(game, "B", counter, [ability.ref])
                self.resolve_top(game)
                self._minions(game)
                if copy:
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    self._accept(game, "A", {"action_id": "choose", "pay": True})
                    if game.state.pending_decision.kind == "semantic.choice":
                        self._accept(game, "A", {"action_id": "choose"})
                    copied, = game.state.stack
                    self.assertEqual(5, copied.context["linked_entry_life"])
                self.assertIsNone(self.resolve(game))
                self._minions(game, *((5,) if copy else ()))
                self.assertEqual(35, game.state.players["A"].life)
                self.replay(game, load=True)

    def test_processor_size_color_and_types(self):
        game, source = self._payment_game(119418)
        self._begin_payment(game)
        self._enter(game, source, 11)
        self._activate(game, source)
        self._minions(game)
        self.assertIsNone(self.resolve(game))
        self._minions(game, 11)
        token, = self.tokens(game, MINION)
        self.assertFalse(token.counters)
        self.assertFalse(token.tapped)
        self.replay(game, load=True)

    def test_processor_zero_toughness_and_boost(self):
        for boost in (False, True):
            with self.subTest(boost=boost):
                game, source = self._payment_game(119419 + boost)
                if boost:
                    self.add(game.engine, "Glorious Anthem")
                self._begin_payment(game)
                self._enter(game, source, 0)
                self._activate(game, source)
                start = len(game.state.events)
                self.assertIsNone(self.resolve(game))
                if boost:
                    self._minions(game, 1, boost=1)
                    token, = self.tokens(game, MINION)
                    self.assertFalse(token.counters)
                else:
                    self._minions(game)
                    ceased, = [row for event in game.state.events[start:] if event.code == "state.objects_ceased"
                               for row in event.details["objects"] if row["kind"] == "token"]
                    self.assertEqual("graveyard", ceased["zone"])
                    self.assertTrue(any(card.ref == ceased["object"] and card.printed_name == MINION
                                        for card in game.state.cards.values()))
                self.replay(game, load=True)

    def test_processor_quantity_replacement(self):
        game, source = self._payment_game(119421)
        self.add(game.engine, "Parallel Lives")
        self._begin_payment(game)
        self._enter(game, source, 6)
        self._activate(game, source)
        self.assertIsNone(self.resolve(game))
        self._minions(game, 6, 6)
        self.assertEqual(34, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_processor_authority_and_privacy(self):
        game, source = self._payment_game(119422)
        private = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="hidden-payment-control")
        second = self.add(game.engine, PROCESSOR, zone="hand", ref="second-life-artifact")
        self._begin_payment(game)
        self.cast_for(game, "A", source)
        command = self._entry_payment(game, 7)
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(principal, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(command["replacement"], json.dumps(packet))
            self.assertNotIn(second.ref, json.dumps(packet))
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))
        self._deny(game, "B", command)
        self._accept(game, "A", command)
        self._deny(game, "A", command)
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", second)
        next_command = self._entry_payment(game, 3)
        self._deny(game, "A", command)
        self._accept(game, "A", next_command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(30, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_processor_rollback_and_replay(self):
        from quorune.effect_runtime import life_effects
        from quorune.errors import GameRuleError

        game, source = self._payment_game(119423)
        self._begin_payment(game)
        self.cast_for(game, "A", source)
        command = self._entry_payment(game, 10)
        game = self.replay(game, load=True)
        commit = life_effects.commit_life_payment

        def fail_after_payment(host, plan, **kwargs):
            commit(host, plan, **kwargs)
            self.assertEqual(30, host.state.players["A"].life)
            raise GameRuleError("Injected failure after linked life payment")

        with patch.object(life_effects, "commit_life_payment", side_effect=fail_after_payment) as injected:
            self._deny(game, "A", command)
            self.assertTrue(injected.called)
        self.assertEqual("stack", game.state.cards[source.object_id].zone)
        self.assertEqual(40, game.state.players["A"].life)
        self._accept(game, "A", command)
        self.assertIsNone(self.resolve(game))
        self._linked_value(game, source, 10)
        game = self.replay(game, load=True)
        self._activate(game, source)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self._minions(game, 10)
        self.replay(game, load=True)

    def test_processor_source_and_dependency_controls(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import generated_programs
        from quorune.replacement_effects import SetField
        from quorune.rules.capabilities import CapabilityRegistry, read_capability_registry_document
        from quorune.rules.entry_pay_life_counters import linked_program_dependencies
        from quorune.semantic_runtime.entry_designations import LinkedLifeEntryHandler
        from quorune.semantic_runtime.zone_replacement_model import ZoneChangeSubjectSnapshot
        from quorune.semantic_runtime.zone_replacement_registry import ZoneDestinationReplacementHandler
        from quorune.semantic_runtime.zone_replacements import collect_zone_change_replacement_effects
        from quorune.semantics import SemanticProgram

        record = self.db.by_oracle_id(PROCESSOR_ID)
        self.assertEqual((PROCESSOR, PROCESSOR_TEXT), (record.name, record.oracle_text))
        for capability in (LINKED_PAYMENT, "life.change.effect", "token.creation.fixed_definition"):
            self.assert_shared_capability_required(PROCESSOR_ID, capability)
        game, source = self._payment_game(119424)
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        entry, = [row for row in programs if row.event == "zone.change"]
        activation, = [row for row in programs if row.event == "activate"]
        self.assertEqual("ability:ab2", activation.ability_id)

        # The entry writer only chooses a price. Destination rewriting belongs to a separate handler.
        destination = "zone.change.destination_replacement"
        required = {LINKED_PAYMENT, "life.change.effect", "token.creation.fixed_definition"}
        writer = LinkedLifeEntryHandler()
        self.assertEqual(required, set(writer.capability_dependencies))
        writer.validate(entry.handlers[0])
        self.assertEqual(("all", "zone.change"), (entry.active_zone, entry.event))
        document = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row = next(c for c in document["capabilities"] if c["id"] == destination)
        row.update(status="blocked", blockers=["Withhold generic redirects for the entry-only witness"])
        limited = CapabilityRegistry(document)
        limited.mark_evidence_verified(self.registry.evidence_fingerprint)
        for profile in ("traditional", "commander_duel", "commander_review"):
            self.assertTrue(self.registry.closure((destination,), profile=profile).trusted)
            self.assertFalse(limited.closure((destination,), profile=profile).trusted)
            self.assertEqual(required, set(limited.closure((LINKED_PAYMENT,), profile=profile).reachable))
            ir = compile_oracle_card(record, capability_registry=limited, capability_profile=profile)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            programs = generated_programs(self.db, record, capability_registry=limited, capability_profile=profile)
            for event in ("zone.change", "activate"):
                current, = [p for p in programs if p.event == event]
                self.assertEqual(required, set(linked_program_dependencies(current)))
                bound = bind_semantic_program_runtime(current, capability_registry=limited, profile=profile)
                self.assertTrue(bound["strict"], bound["blockers"])
                self.assertNotIn(destination, bound["capability_closure"]["reachable"])
                self.assertNotIn(destination, bound["required_registered_capabilities"])

        subject = ZoneChangeSubjectSnapshot(
            object_id=source.object_id, object_ref=source.ref, logical_object_id=source.logical_object_id,
            owner=source.owner, controller=None, origin="hand", destination="battlefield",
            destination_controller="A", entry_face_id="front", object_types=("artifact",), is_card_object=True,
        )
        limited_entry, = [p for p in programs if p.event == "zone.change"]
        choices = writer.subject_replacement_effects(
            limited_entry.handlers[0], subject=subject, component_id=f"{limited_entry.key}:0",
            host=game.engine, simultaneous_departures=(),
        )
        self.assertEqual([(SetField("entry_linked_life", n),) for n in range(41)],
                         [choice.operations for choice in choices])

        # A syntactically valid competing replacement with no authority cannot join the choice.
        rival = self.add(game.engine, "Generic Bound Body", seat="B")
        handler = ZoneDestinationReplacementHandler()
        descriptor = {
            "handler_id": handler.handler_id, "schema_version": 1, "event": "zone.change",
            "condition": {"destination": "battlefield", "owner_relation": "opponent", "object_kind": "card"},
            "destination": "exile", "counters": {},
        }
        candidate = SemanticProgram(
            key=f"{rival.oracle_id}:static:front:redirect", oracle_id=rival.oracle_id,
            label="Untrusted competing entry redirect", ability_id="static:front:redirect",
            event="zone.change", active_zone="battlefield", handlers=[descriptor],
        )
        redirect = handler.source_replacement_effect(
            descriptor, source_ref=rival.ref, source_controller="B", component_id=f"{candidate.key}:0",
        )
        self.assertEqual((SetField("destination", "exile"),), redirect.operations)
        denied = bind_semantic_program_runtime(candidate, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(denied["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + destination, denied["blockers"])
        unauthorized = replace(
            candidate, capability_dependencies=[destination],
            capability_closure=limited.closure((destination,), profile="commander_review").to_dict(),
        )
        denied = bind_semantic_program_runtime(unauthorized, capability_registry=limited, profile="commander_review")
        self.assertFalse(denied["strict"])
        self.assertIn("capability:closure_untrusted", denied["blockers"])
        self.assertIn(f"status:{destination}:blocked", denied["capability_closure"]["blockers"])
        self.assertFalse(game.engine.semantic_program_is_current_trusted(unauthorized))
        self._begin_payment(game)
        self.cast_for(game, "A", source)
        catalog = game.engine.semantics
        original = catalog.runtime_handler_programs_for_oracle

        def include_competitor(oracle_id, *, active_zone, event):
            rows = original(oracle_id, active_zone=active_zone, event=event)
            if (oracle_id, active_zone, event) == (rival.oracle_id, "battlefield", "zone.change"):
                return [*rows, unauthorized]
            return rows

        with patch.object(catalog, "runtime_handler_programs_for_oracle", side_effect=include_competitor) as read:
            effects = collect_zone_change_replacement_effects(game.engine, sources=[rival])
            read.assert_any_call(rival.oracle_id, active_zone="battlefield", event="zone.change")
            self.assertNotIn(redirect.effect_id, {effect.effect_id for effect in effects})
            choose = self._entry_payment(game, 3)
        self._deny(game, "A", {"action_id": "choose", "replacement": redirect.effect_id})
        self.assertEqual("stack", game.state.cards[source.object_id].zone)
        self.assertNotIn("linked_entry_life", game.state.cards[source.object_id].annotations)
        self.assertEqual(40, game.state.players["A"].life)
        self._accept(game, "A", choose)
        self.assertIsNone(self.resolve(game))
        self._linked_value(game, source, 3)
        self.assertEqual(37, game.state.players["A"].life)
        self._minions(game)

        for program in (entry, activation):
            self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
            self.assertIn(LINKED_PAYMENT, linked_program_dependencies(program))
        for change in ({"quantity": True}, {"linked_entry_life": False}, {"controller": "B"},
                       {"quantity": 2}, {"extra": 1}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                linked_program_dependencies(replace(activation, effects=[{**activation.effects[0], **change}]))
        with self.assertRaises(ValueError):
            linked_program_dependencies(replace(activation, cost_schema={**activation.cost_schema, "tap_source": False}))
