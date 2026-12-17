"""Parse one isolated keyword action, without claiming its enclosing ability."""

from ..rules.clash import ClashInstruction


def compile_clash(text: str) -> ClashInstruction | None:
    if type(text) is not str:
        return None
    normalized = " ".join(text.split()).casefold()
    return next((action for action in ClashInstruction
                 if action.value.casefold() == normalized), None)
