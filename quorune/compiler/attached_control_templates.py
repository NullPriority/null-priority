from __future__ import annotations

from . import regex_working_set as re

from ..rules.attached_control import AttachedControlSpec, ATTACHED_CONTROL_CAPABILITY


def attached_control_handler(text: str):
    if re.fullmatch(
        r'You control enchanted (?:artifact(?: creature)?|creature|enchantment|land|permanent)\.?',
        text.strip(), re.I,
    ) is None:
        return None
    return 'static-attached-control-v1',AttachedControlSpec().to_descriptor(),ATTACHED_CONTROL_CAPABILITY
