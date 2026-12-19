from __future__ import annotations

from types import MethodType
from typing import Any

from .ability_fragments import (
    AbilityFragmentError,
    StaticAbilityFragment,
    canonical_ability_fragments,
    static_keyword_scope_keywords,
)
from .carddb_characteristics import _copy_values, base_card_characteristics, copiable_card_characteristics
from .compiled_ability_fragments import (
    compiled_ability_fragment_dicts,
    compiled_enchant_spec,
    compiled_static_ability_fragments,
)
from .compiled_activated_abilities import (
    compiled_activated_ability_dicts,
)
from .enchant_spec import EnchantSpec
from .characteristic_read_frames import read_characteristic_field
from .continuous_effect_model import Layer

_BASE_CHAR_HELPERS: tuple | None = None


def _base_char_helpers():
    global _BASE_CHAR_HELPERS
    if _BASE_CHAR_HELPERS is None:
        from .preparation import compiled_prepare_spell
        from .preparation_model import PREPARE_SPELL_FIELD
        from .rules import current_face_keywords
        from .rules.fuse import fuse_characteristic_values
        from .rules.prototype import prototype_characteristic_values
        from .rules.station_symbols import compiled_station_symbols
        _BASE_CHAR_HELPERS = (
            compiled_station_symbols,
            compiled_prepare_spell,
            PREPARE_SPELL_FIELD,
            prototype_characteristic_values,
            fuse_characteristic_values,
            current_face_keywords,
        )
    return _BASE_CHAR_HELPERS


class AbilityFragmentHostMixin:
    """Narrow runtime facade for trusted compiled ability fragments."""

    def _copyable_characteristics(self,card):
        from .face_down_copy import current_face_down_copy_values
        status_values=current_face_down_copy_values(self,card)
        if status_values is not None:return status_values
        from .rules.first_main_named_copy import latest_named_copy_values
        if named_copy := latest_named_copy_values(self,card):
            return _copy_values(named_copy)
        if card.permanent_composition is not None:
            from .composition_characteristics import composition_values_for_copy

            return _copy_values(composition_values_for_copy(
                card, self._effective_card_data(card, maximum_layer=Layer.COPY)
            ))
        record=self.card_record(card)
        base=self._read_live_compiled_base(card)
        from .rules.room_copy_values import capture_room_copy_faces, room_copy_characteristics
        from .shared_type_doors import SHARED_TYPE_COPY_FIELD
        result = copiable_card_characteristics(card, record, base, host=self)
        if SHARED_TYPE_COPY_FIELD in result:
            return room_copy_characteristics(card, result)
        faces = capture_room_copy_faces(self, card, record)
        if faces:
            result[SHARED_TYPE_COPY_FIELD] = faces
        return result

    def _spell_copy_characteristics(self,card):
        from .token_copy_faces import spell_copy_characteristics
        return _copy_values(spell_copy_characteristics(self, card))

    def _compiled_ability_fragments(
        self,
        card: Any,
        *,
        face_name: str | None = None,
    ) -> tuple[StaticAbilityFragment, ...]:
        return compiled_static_ability_fragments(
            self,
            card,
            face_name=face_name,
        )

    def _effective_ability_fragments(
        self,
        card: Any,
        *,
        error_type: type[Exception] | None = None,
    ) -> tuple[StaticAbilityFragment, ...]:
        """Return one canonical current static-ability snapshot."""

        try:
            return canonical_ability_fragments(
                read_characteristic_field(self, card, "ability_fragments", (), maximum_layer=Layer.ABILITY)
            )
        except AbilityFragmentError as exc:
            if error_type is None:
                raise
            raise error_type(str(exc)) from exc

    def _compiled_enchant_spec(
        self,
        card: Any,
        *,
        face_name: str | None = None,
    ) -> EnchantSpec | None:
        return compiled_enchant_spec(
            self,
            card,
            face_name=face_name,
        )

    def _compiled_ability_fragment_dicts(
        self,
        card: Any,
        *,
        face_name: str | None = None,
        error_type: type[Exception] | None = None,
        record: Any = None,
    ) -> list[dict[str, Any]]:
        return compiled_ability_fragment_dicts(
            self,
            card,
            face_name=face_name,
            error_type=error_type,
            record=record,
        )

    def _compiled_fragment_fields(self, card, record, error_type):
        """Read compiled fragments and the keyword-scope hint from one owner."""
        read_fragments = self._compiled_ability_fragment_dicts
        if (type(read_fragments) is MethodType and read_fragments.__self__ is self
                and read_fragments.__func__ is _STOCK_HOST_FRAGMENT_READ
                and _STOCK_HOST_FRAGMENT_READ.__code__ is _STOCK_HOST_FRAGMENT_CODE
                and compiled_ability_fragment_dicts is _STOCK_COMPILED_FRAGMENT_READ
                and compiled_ability_fragment_dicts.__code__ is _STOCK_COMPILED_FRAGMENT_CODE
                and static_keyword_scope_keywords is _STOCK_KEYWORD_SCOPE_READ
                and static_keyword_scope_keywords.__code__ is _STOCK_KEYWORD_SCOPE_CODE):
            return compiled_ability_fragment_dicts(
                self, card, error_type=error_type, record=record, _keyword_hint=True,
            )
        return read_fragments(card, error_type=error_type, record=record), False

    def _compiled_base_characteristics(
        self,
        card: Any,
        record: Any,
        *,
        error_type: type[Exception] | None = None,
        public_zone_front_faces: bool = False,
        _retain_activated_models: bool = False,
    ) -> dict[str, Any]:
        if getattr(card,'permanent_composition',None) is not None:
            from .composition_characteristics import composition_copiable_values
            return composition_copiable_values(card.permanent_composition)
        base = base_card_characteristics(
            card,
            record,
            cast_face_version=getattr(getattr(self, "state", None), "cast_face_offers_version", None),
            public_zone_front_faces=public_zone_front_faces,
            split_permanent_face_values_version=getattr(
                getattr(self, "state", None), "split_permanent_face_values_version", None,
            ),
        )
        (
            compiled_station_symbols,
            compiled_prepare_spell,
            prepare_spell_field,
            prototype_characteristic_values,
            fuse_characteristic_values,
            current_face_keywords_mod,
        ) = _base_char_helpers()
        if compiled_station_symbols(self, card, record=record) is not None:
            # CR721.2: the P/T box belongs to the symbol's static effect,
            # rather than unconditional printed characteristics.
            base.update(power=None, toughness=None)
        prepare_spell = compiled_prepare_spell(self, card, record=record)
        if prepare_spell is not None:
            base[prepare_spell_field] = prepare_spell.to_dict()
        base.update(prototype_characteristic_values(card))
        base.update(fuse_characteristic_values(card))
        base['keywords'] = current_face_keywords_mod.current_printed_face_keywords(self, card, record, base)
        base["ability_fragments"], no_scope = self._compiled_fragment_fields(card, record, error_type)
        scoped_keywords = () if no_scope else {
            keyword.casefold()
            for keyword in static_keyword_scope_keywords(
                base["ability_fragments"]
            )
        }
        if scoped_keywords:
            base["keywords"] = [
                keyword
                for keyword in base.get("keywords", ())
                if str(keyword).casefold() not in scoped_keywords
            ]
        activation_catalog = compiled_activated_ability_dicts
        if (_retain_activated_models and activation_catalog is _STOCK_ACTIVATION_CATALOG
                and activation_catalog.__code__ is _STOCK_ACTIVATION_CATALOG_CODE):
            base["activated_abilities"] = activation_catalog(
                self, card, error_type=error_type, record=record, _retain_models=True,
            )
        else:
            base["activated_abilities"] = activation_catalog(
                self, card, error_type=error_type, record=record,
            )
        return base


_STOCK_ACTIVATION_CATALOG = compiled_activated_ability_dicts
_STOCK_ACTIVATION_CATALOG_CODE = _STOCK_ACTIVATION_CATALOG.__code__
_STOCK_HOST_FRAGMENT_READ = AbilityFragmentHostMixin._compiled_ability_fragment_dicts
_STOCK_HOST_FRAGMENT_CODE = _STOCK_HOST_FRAGMENT_READ.__code__
_STOCK_COMPILED_FRAGMENT_READ = compiled_ability_fragment_dicts
_STOCK_COMPILED_FRAGMENT_CODE = compiled_ability_fragment_dicts.__code__
_STOCK_KEYWORD_SCOPE_READ = static_keyword_scope_keywords
_STOCK_KEYWORD_SCOPE_CODE = static_keyword_scope_keywords.__code__


__all__ = ["AbilityFragmentHostMixin"]
