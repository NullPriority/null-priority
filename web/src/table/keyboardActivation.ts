type ActivationEvent = { key: string; code: string; repeat: boolean; isComposing: boolean };

export function tableKeyboardActivation(event: ActivationEvent, editable: boolean) {
  const activation = event.key === "Enter" || event.key === " " || (event.isComposing && event.code === "Enter");
  if (!activation) return undefined;
  if (event.isComposing || event.repeat) {
    // Editors keep native whitespace and IME handling. A form must not use
    // that key event as an implicit confirmation.
    return editable ? "editing" : "block";
  }
  return "allow";
}
