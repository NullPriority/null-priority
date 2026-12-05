"""Recognize the complete printed conditional keeper spell."""
from _quorune_rules_native import native_mythos_keep_paid_colors
from ..rules.mythos_keep_types import TEMPLATE, effect


def mythos_template(text):
    if not native_mythos_keep_paid_colors(' '.join(text.split())):return None
    return TEMPLATE,(effect(),),None,('fixed-affected-player-sacrifice','sacrifice')
