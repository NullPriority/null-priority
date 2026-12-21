"""Use the same typed owner to offer and settle optional creature payments."""


def payment_owner(action):
    if action == "attacker_discard_draw":
        from ..rules import attack_discard
        return attack_discard
    if action in ("attack_sacrifice_draw_subtype_bonus", "sacrifice_subtype_return_others"):
        from ..rules import tribal_sacrifice
        return tribal_sacrifice
    if action == "attack_sacrifice_combat_mana":
        from ..rules import attack_sacrifice_combat_mana
        return attack_sacrifice_combat_mana
    if action == "etb_discard_draw_nonland_tokens":
        from ..rules import etb_discard_draw_nonland_tokens
        return etb_discard_draw_nonland_tokens
    return None
