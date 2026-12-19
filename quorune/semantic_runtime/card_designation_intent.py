"""A typed designation assignment and its optional linked land-name scope."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class SetCardDesignationIntent:
    object_ref: str
    designation: Literal[
        "chosen_name", "chosen_creature_type", "chosen_color", "chosen_faction",
        "chosen_jeskai_temur_faction", "chosen_temur_sultai_faction", "last_noted_mana_type", "chosen_basic_land_type", "chosen_number",
    ]
    value: str
    actor: str
    reason: str
    apply_as_subtype: bool = False
    land_name_scope: tuple[str, str] | None = None

    noted_charge_key: str | None = None

    def __post_init__(self) -> None:
        if self.noted_charge_key is not None and (
            self.designation != "last_noted_mana_type" or type(self.noted_charge_key) is not str
            or not self.noted_charge_key
        ):
            raise ValueError("Invalid noted mana charge identity")
        if self.designation not in {
            "chosen_name",
            "chosen_creature_type",
            "chosen_color",
            "chosen_faction",
            "chosen_jeskai_temur_faction",
            "chosen_temur_sultai_faction",
            "chosen_basic_land_type",
            "chosen_number",
            "last_noted_mana_type",
        }:
            raise ValueError("Card designation kind is unsupported")
        if any(
            type(value) is not str or not value
            for value in (
                self.object_ref,
                self.value,
                self.actor,
                self.reason,
            )
        ):
            raise ValueError(
                "Card designation identifiers and text must be nonempty strings"
            )
        if type(self.apply_as_subtype) is not bool:
            raise ValueError("Designation subtype application must be boolean")
        if self.land_name_scope is not None and (
            self.designation != "chosen_name" or type(self.land_name_scope) is not tuple
            or len(self.land_name_scope) != 2 or any(type(value) is not str or not value for value in self.land_name_scope)
        ):
            raise ValueError("A linked land name requires the original source and entry ability")
        if self.apply_as_subtype and self.designation != "chosen_creature_type":
            raise ValueError(
                "Only a chosen creature type may become a subtype"
            )
        if self.designation == "chosen_color" and self.value not in tuple("WUBRG"):
            raise ValueError("A chosen color must be one WUBRG symbol")
        if self.designation == "last_noted_mana_type":
            from ..rules.noted_mana import NOTED_MANA_TYPES

            if self.value not in NOTED_MANA_TYPES:
                raise ValueError("Noted mana requires one ordinary mana type")
        if self.designation in {"chosen_basic_land_type", "chosen_number"}:
            from ..entry_designations import EntryDesignationKind, validate_designation

            kind = (EntryDesignationKind.NUMBER_ONE_TO_TEN if self.designation == "chosen_number"
                    else EntryDesignationKind.BASIC_LAND_TYPE)
            validate_designation(kind, self.value)
        if self.designation in {"chosen_faction", "chosen_jeskai_temur_faction", "chosen_temur_sultai_faction"}:
            from ..entry_designations import EntryDesignationKind, validate_designation

            kind = (EntryDesignationKind.FACTION if self.designation == "chosen_faction"
                    else EntryDesignationKind.TEMUR_SULTAI_FACTION if self.designation == "chosen_temur_sultai_faction"
                    else EntryDesignationKind.JESKAI_TEMUR_FACTION)
            validate_designation(kind, self.value)
