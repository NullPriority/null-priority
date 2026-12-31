"""Recognize the complete printed conditional keeper spell."""
from ..native_rules import native
native_mythos_keep_paid_colors = native.native_mythos_keep_paid_colors
from ..rules.mythos_keep_types import TEMPLATE, effect


def mythos_template(text):
    if not native_mythos_keep_paid_colors(' '.join(text.split())):return None
    return TEMPLATE,(effect(),),None,('fixed-affected-player-sacrifice','sacrifice')
