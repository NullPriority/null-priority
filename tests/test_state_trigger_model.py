"""CR603.8: pending instances, not priority decisions, suppress a state trigger."""
from dataclasses import replace
import tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from quorune.compiler.public_state_queries import fixed_public_state_condition
from quorune.state_trigger_model import PublicStateTriggerSpec, STATE_TRIGGER_EVENT, STATE_TRIGGER_IDENTITY
from quorune.rules.state_triggers import state_trigger_available,state_trigger_runtime_dependencies
from quorune.semantics import SemanticProgram,SemanticRegistry
from quorune.model import StackItem
from quorune.trigger_batches import PendingTriggerItem,create_pending_trigger_batch
from quorune.source_maintenance import SourceMaintenanceSpec

def spec():return PublicStateTriggerSpec(fixed_public_state_condition('you control no artifacts',source_name='Generic State Source'))

def program(key='state-model',event=STATE_TRIGGER_EVENT):
    s=spec()
    return SemanticProgram(key=key,label='Public condition',ability_id='trigger:front:n1',active_zone='battlefield',event=event,
        event_condition=s.event_condition(),effects=[SourceMaintenanceSpec().effect()])

class StateTriggerModelTests(unittest.TestCase):
    def test_state_subscription_codec_and_runtime_shape_are_closed(self):
        s=spec();self.assertEqual(s,PublicStateTriggerSpec.from_dict(s.to_dict()));self.assertEqual(s,PublicStateTriggerSpec.from_condition(s.event_condition()))
        for change in ({'schema_version':True},{'schema_version':2},{'extra':0}):
            with self.assertRaises(ValueError):PublicStateTriggerSpec.from_dict({**s.to_dict(),**change})
        for change in ({'op':'eq'},{'value':1},{'extra':True}):
            with self.assertRaises(ValueError):PublicStateTriggerSpec.from_condition({**s.event_condition(),**change})
        p=program();self.assertIn('trigger.state.fixed_public_condition',state_trigger_runtime_dependencies(p))
        for p in (replace(p,event='step.begin'),replace(p,active_zone='hand'),replace(p,target_schema={'count':1}),replace(p,effects=[])):
            with self.assertRaises(ValueError):state_trigger_runtime_dependencies(p)

    def test_pending_stack_and_immutable_batches_suppress_only_the_same_incarnation(self):
        source=SimpleNamespace(zone='battlefield',phased_out=False,object_id='source',logical_object_id='source@0')
        p=program();state=SimpleNamespace(stack=[],pending_trigger_batches=[]);host=SimpleNamespace(state=state,_fixed_public_state_condition_holds=lambda *_:True)
        self.assertTrue(state_trigger_available(host,source,p))
        item=StackItem('id:S1','S1','triggered_ability','A','State',source_object_id='source',semantic_key=p.key,context={STATE_TRIGGER_IDENTITY:'source@0'})
        state.stack.append(item);self.assertFalse(state_trigger_available(host,source,p));state.stack.clear();self.assertTrue(state_trigger_available(host,source,p))
        batch=create_pending_trigger_batch(batch_id='batch',ref='TB1',items=[PendingTriggerItem.from_dict(item.to_dict())],apnap_order=['A','B'],turn_sequence=1,priority_epoch=1);state.pending_trigger_batches=[batch]
        self.assertFalse(state_trigger_available(host,source,p));source.logical_object_id='source@1';self.assertTrue(state_trigger_available(host,source,p));source.phased_out=True;self.assertFalse(state_trigger_available(host,source,p))

    def test_pending_latch_omission_mutant_is_killed(self):
        import quorune.rules.state_triggers as owner
        source=SimpleNamespace(zone='battlefield',phased_out=False,object_id='source',logical_object_id='source@0');p=program()
        item=StackItem('id:S1','S1','triggered_ability','A','State',source_object_id='source',semantic_key=p.key,context={STATE_TRIGGER_IDENTITY:'source@0'})
        host=SimpleNamespace(state=SimpleNamespace(stack=[item],pending_trigger_batches=[]),_fixed_public_state_condition_holds=lambda *_:True)
        def witness():self.assertFalse(owner.state_trigger_available(host,source,p))
        witness()
        with patch.object(owner,'_same_occurrence',return_value=False),self.assertRaises(AssertionError):witness()

    def test_registry_event_index_tracks_replace_remove_and_exact_reload(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'registry.json';registry=SemanticRegistry(path,include_builtin_packs=False);self.assertEqual((),registry.programs_for_event(STATE_TRIGGER_EVENT))
            p=program();registry.put(p);self.assertEqual((p,),registry.programs_for_event(STATE_TRIGGER_EVENT));registry.put(replace(p,event='step.begin',event_condition=None));self.assertEqual((),registry.programs_for_event(STATE_TRIGGER_EVENT))
            registry.put(p);loaded=SemanticRegistry(path,include_builtin_packs=False);self.assertEqual([p.to_dict()],[v.to_dict() for v in loaded.programs_for_event(STATE_TRIGGER_EVENT)]);loaded.remove(p.key);registry.load();self.assertEqual((),registry.programs_for_event(STATE_TRIGGER_EVENT))

    def test_source_relative_absence_and_snow_use_existing_public_quantity_shapes(self):
        from quorune.compiler.state_trigger_nodes import _state_condition
        c=_state_condition('you control no other creatures','Generic State Source');self.assertTrue(c.quantity.exclude_source)
        c=_state_condition('you control no snow lands','Generic State Source');self.assertEqual(('snow',),c.quantity.query.supertypes_all)
        self.assertIsNone(_state_condition('you control no permanents of the chosen color','Generic State Source'))

    def test_latent_enchantment_state_trigger_specs_and_intervening_if(self):
        from quorune.resolution_characteristic_model import (
            CHARACTERISTIC_OPERATION,
            INDEFINITE_SOURCE_ANIMATION_CAPABILITY,
            INDEFINITE_SOURCE_ANIMATION_VERSION,
            FixedResolutionCharacteristicsSpec,
            IndefiniteSourceAnimationSpec,
        )
        from quorune.state_trigger_model import (
            ANY_PLAYER_EMPTY_HAND_VERSION,
            OPPONENT_CREATURE_POWER_VERSION,
            any_player_empty_hand_condition,
            latent_enchantment_intervening_condition,
        )

        power_spec = PublicStateTriggerSpec(
            None,
            schema_version=OPPONENT_CREATURE_POWER_VERSION,
            opponent_power_at_least=4,
        )
        empty_spec = PublicStateTriggerSpec(
            any_player_empty_hand_condition(),
            schema_version=ANY_PLAYER_EMPTY_HAND_VERSION,
        )
        for s in (power_spec, empty_spec):
            self.assertEqual(s, PublicStateTriggerSpec.from_dict(s.to_dict()))
            cond = s.event_condition()
            self.assertEqual({"all"}, set(cond))
            self.assertEqual(latent_enchantment_intervening_condition(), cond["all"][1])
            self.assertEqual(s, PublicStateTriggerSpec.from_condition(cond))
            # Tampered intervening-if wrapper must fail closed.
            with self.assertRaises(ValueError):
                PublicStateTriggerSpec.from_condition({"all": [cond["all"][0], {"field": "wrong", "op": "truthy", "value": True}]})
            with self.assertRaises(ValueError):
                PublicStateTriggerSpec.from_condition({"all": [cond["all"][0]]})
        self.assertEqual(
            {"schema_version": OPPONENT_CREATURE_POWER_VERSION, "opponent_power_at_least": 4},
            power_spec.to_dict(),
        )
        self.assertIn("condition.creature.fixed_numeric_exists", power_spec.capabilities)

        # Negative: malformed/mismatched condition shapes fail closed.
        for args in (
            (any_player_empty_hand_condition(), OPPONENT_CREATURE_POWER_VERSION, 4),
            (None, OPPONENT_CREATURE_POWER_VERSION, -1),
            (None, OPPONENT_CREATURE_POWER_VERSION, True),
            (None, OPPONENT_CREATURE_POWER_VERSION, None),
            (any_player_empty_hand_condition(), ANY_PLAYER_EMPTY_HAND_VERSION, 4),
            (fixed_public_state_condition('you control no artifacts', source_name='S'), ANY_PLAYER_EMPTY_HAND_VERSION, None),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                PublicStateTriggerSpec(*args)
        for bad_dict in (
            {"schema_version": OPPONENT_CREATURE_POWER_VERSION, "condition": any_player_empty_hand_condition().to_dict()},
            {"schema_version": OPPONENT_CREATURE_POWER_VERSION, "opponent_power_at_least": 4, "extra": True},
        ):
            with self.subTest(bad_dict=bad_dict), self.assertRaises(ValueError):
                PublicStateTriggerSpec.from_dict(bad_dict)

        # Runtime dependency check binds indefinite source animation effect.
        animation_effect = {
            "op": CHARACTERISTIC_OPERATION,
            "schema_version": INDEFINITE_SOURCE_ANIMATION_VERSION,
            "characteristics": IndefiniteSourceAnimationSpec(
                FixedResolutionCharacteristicsSpec(
                    card_types=("Creature",),
                    creature_subtypes=("Beast",),
                    retain_types=False,
                    retain_creature_subtypes=False,
                    base_power=4,
                    base_toughness=4,
                ),
                None,
            ).to_dict(),
            "card": "$source.zone_object",
        }
        prog = SemanticProgram(
            key="latent-predators",
            label="Hidden Predators",
            ability_id="trigger:front:n1",
            active_zone="battlefield",
            event=STATE_TRIGGER_EVENT,
            event_condition=power_spec.event_condition(),
            effects=[animation_effect],
        )
        deps = state_trigger_runtime_dependencies(prog)
        self.assertIn("trigger.state.fixed_public_condition", deps)
        self.assertIn("condition.creature.fixed_numeric_exists", deps)
        self.assertIn(INDEFINITE_SOURCE_ANIMATION_CAPABILITY, deps)
        with self.assertRaises(ValueError):
            state_trigger_runtime_dependencies(replace(prog, effects=[SourceMaintenanceSpec().effect()]))
        with self.assertRaises(ValueError):
            state_trigger_runtime_dependencies(replace(prog, effects=[{**animation_effect, "card": "$target.0"}]))

        # Opponent-power evaluation + intervening-if enchantment check.
        source = SimpleNamespace(
            zone="battlefield", phased_out=False, controller="A",
            object_id="hp", logical_object_id="hp@0",
        )
        big_opp = SimpleNamespace(zone="battlefield", phased_out=False, controller="B", object_id="big-opp")
        small_opp = SimpleNamespace(zone="battlefield", phased_out=False, controller="B", object_id="small-opp")
        big_own = SimpleNamespace(zone="battlefield", phased_out=False, controller="A", object_id="big-own")

        def make_host(cards, stats, *, opp_in_game=True, source_types=({"enchantment"}, set())):
            return SimpleNamespace(
                state=SimpleNamespace(
                    stack=[],
                    pending_trigger_batches=[],
                    players={
                        "A": SimpleNamespace(in_game=True),
                        "B": SimpleNamespace(in_game=opp_in_game),
                    },
                    cards={c.object_id: c for c in (source, *cards)},
                    turn_order=("A", "B"),
                    teams=None,
                ),
                _effective_type_parts=lambda card: source_types if card.object_id == "hp" else ({"creature"}, {"beast"}),
                _numeric_stat=lambda oid, stat: stats.get(oid) if stat == "power" else None,
            )

        self.assertTrue(state_trigger_available(make_host((big_opp,), {"big-opp": 4}), source, prog))
        self.assertFalse(state_trigger_available(make_host((small_opp,), {"small-opp": 3}), source, prog))
        self.assertFalse(state_trigger_available(make_host((big_own,), {"big-own": 4}), source, prog))
        self.assertFalse(state_trigger_available(make_host((big_opp,), {"big-opp": 4}, opp_in_game=False), source, prog))
        self.assertFalse(state_trigger_available(make_host((big_opp,), {"big-opp": None}), source, prog))
        self.assertFalse(state_trigger_available(
            make_host((big_opp,), {"big-opp": 4}, source_types=({"creature"}, {"beast"})), source, prog,
        ))
        phased = SimpleNamespace(zone="battlefield", phased_out=True, controller="B", object_id="big-opp")
        self.assertFalse(state_trigger_available(make_host((phased,), {"big-opp": 4}), source, prog))

        # Empty-hand intervening-if check.
        empty_prog = replace(prog, key="latent-croc", event_condition=empty_spec.event_condition())
        empty_state = SimpleNamespace(stack=[], pending_trigger_batches=[])
        enchantment_host = SimpleNamespace(
            state=empty_state,
            _fixed_public_state_condition_holds=lambda *_: True,
            _effective_type_parts=lambda _src: ({"enchantment"}, set()),
        )
        self.assertTrue(state_trigger_available(enchantment_host, source, empty_prog))
        creature_host = SimpleNamespace(
            state=empty_state,
            _fixed_public_state_condition_holds=lambda *_: True,
            _effective_type_parts=lambda _src: ({"creature"}, {"crocodile"}),
        )
        self.assertFalse(state_trigger_available(creature_host, source, empty_prog))
        false_host = SimpleNamespace(
            state=empty_state,
            _fixed_public_state_condition_holds=lambda *_: False,
            _effective_type_parts=lambda _src: ({"enchantment"}, set()),
        )
        self.assertFalse(state_trigger_available(false_host, source, empty_prog))

    def test_life_latent_enchantment_state_trigger_specs_and_intervening_if(self):
        from quorune.resolution_characteristic_model import (
            CHARACTERISTIC_OPERATION,
            INDEFINITE_SOURCE_ANIMATION_CAPABILITY,
            INDEFINITE_SOURCE_ANIMATION_VERSION,
            FixedResolutionCharacteristicsSpec,
            IndefiniteSourceAnimationSpec,
        )
        from quorune.state_trigger_model import (
            CONTROLLER_LIFE_AT_MOST_VERSION,
            OPPONENT_LIFE_AT_MOST_VERSION,
            controller_life_at_most_condition,
            latent_enchantment_intervening_condition,
            opponent_life_at_most_condition,
        )

        opp_spec = PublicStateTriggerSpec(
            opponent_life_at_most_condition(10),
            schema_version=OPPONENT_LIFE_AT_MOST_VERSION,
        )
        own_spec = PublicStateTriggerSpec(
            controller_life_at_most_condition(10),
            schema_version=CONTROLLER_LIFE_AT_MOST_VERSION,
        )
        for s in (opp_spec, own_spec):
            self.assertEqual(s, PublicStateTriggerSpec.from_dict(s.to_dict()))
            cond = s.event_condition()
            self.assertEqual({"all"}, set(cond))
            self.assertEqual(latent_enchantment_intervening_condition(), cond["all"][1])
            self.assertEqual(s, PublicStateTriggerSpec.from_condition(cond))
            with self.assertRaises(ValueError):
                PublicStateTriggerSpec.from_condition({"all": [cond["all"][0], {"field": "wrong", "op": "truthy", "value": True}]})

        for fn in (opponent_life_at_most_condition, controller_life_at_most_condition):
            with self.assertRaises(ValueError):
                fn(-1)
            with self.assertRaises(ValueError):
                fn(True)

        # Mismatched condition kind must fail closed.
        with self.assertRaises(ValueError):
            PublicStateTriggerSpec(controller_life_at_most_condition(10), schema_version=OPPONENT_LIFE_AT_MOST_VERSION)
        with self.assertRaises(ValueError):
            PublicStateTriggerSpec(opponent_life_at_most_condition(10), schema_version=CONTROLLER_LIFE_AT_MOST_VERSION)

        effect = {
            "op": CHARACTERISTIC_OPERATION,
            "schema_version": INDEFINITE_SOURCE_ANIMATION_VERSION,
            "characteristics": IndefiniteSourceAnimationSpec(
                FixedResolutionCharacteristicsSpec(
                    card_types=("Creature",),
                    creature_subtypes=("Jackal",),
                    retain_types=False,
                    retain_creature_subtypes=False,
                    base_power=3,
                    base_toughness=2,
                ),
                None,
            ).to_dict(),
            "card": "$source.zone_object",
        }
        prog = SemanticProgram(
            key="latent-jackals",
            label="Lurking Jackals",
            ability_id="trigger:front:n1",
            active_zone="battlefield",
            event=STATE_TRIGGER_EVENT,
            event_condition=opp_spec.event_condition(),
            effects=[effect],
        )
        deps = state_trigger_runtime_dependencies(prog)
        self.assertIn("trigger.state.fixed_public_condition", deps)
        self.assertIn(INDEFINITE_SOURCE_ANIMATION_CAPABILITY, deps)
        source = SimpleNamespace(zone="battlefield", phased_out=False, object_id="lj", logical_object_id="lj@0")
        state = SimpleNamespace(stack=[], pending_trigger_batches=[])
        self.assertTrue(state_trigger_available(
            SimpleNamespace(state=state, _fixed_public_state_condition_holds=lambda *_: True,
                            _effective_type_parts=lambda _s: ({"enchantment"}, set())),
            source, prog,
        ))
        self.assertFalse(state_trigger_available(
            SimpleNamespace(state=state, _fixed_public_state_condition_holds=lambda *_: True,
                            _effective_type_parts=lambda _s: ({"creature"}, {"jackal"})),
            source, prog,
        ))
