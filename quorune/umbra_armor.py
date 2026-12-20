from __future__ import annotations

"""Current Aura-owned protection relationships for destruction planning."""

from typing import Any, Mapping, Protocol

from .ability_fragments import canonical_ability_fragments
from .attachments import attached_object_identity
from .characteristic_evaluation import type_parts
from .model import CardInstance
from .umbra_armor_model import UmbraArmorProtection, UmbraArmorSpec


class UmbraArmorQuery(Protocol):
    state: Any
    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...


def current_umbra_armor_protections(host: UmbraArmorQuery) -> tuple[UmbraArmorProtection, ...]:
    result = []
    for key, aura in sorted(host.state.cards.items()):
        if key != aura.object_id or aura.zone != "battlefield" or aura.phased_out or not aura.attached_to:
            continue
        data = host._effective_card_data(aura)
        _types, subtypes, _supertypes = type_parts(str(data.get("type_line") or ""))
        if "aura" not in subtypes:
            continue
        instances = sum(isinstance(fragment, UmbraArmorSpec)
                        for fragment in canonical_ability_fragments(data.get("ability_fragments", ())))
        recipient = host.state.cards.get(aura.attached_to)
        if recipient is None or recipient.object_id != aura.attached_to or recipient.zone != "battlefield" or recipient.phased_out:
            continue
        # The lightweight query protocol only exposes the forward edge.
        # Authoritative cards must also have the exact reverse edge.
        if recipient is aura or (isinstance(aura, CardInstance)
                                 and attached_object_identity(host.state.cards, aura) is None):
            continue
        from .semantic_runtime.p2_mana_casting_01_runtime import umbra_mystic_bonus_instances
        instances += umbra_mystic_bonus_instances(host, recipient.controller)
        if not instances:
            continue
        for instance in range(instances):
            result.append(UmbraArmorProtection(
                aura.object_id, aura.ref, aura.logical_object_id, aura.controller,
                recipient.object_id, recipient.logical_object_id, recipient.controller, instance,
            ))
    return tuple(result)
