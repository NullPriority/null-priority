import type { KeyboardEvent } from "react";

export function moveCardChoiceFocus(event: KeyboardEvent<HTMLButtonElement>) {
  const key = event.key;
  if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"].includes(key)) return;
  const track = event.currentTarget.parentElement;
  if (!track) return;
  const buttons = [...track.querySelectorAll<HTMLButtonElement>(":scope > .card-choice-button:not(:disabled)")];
  const current = buttons.indexOf(event.currentTarget);
  if (current < 0) return;
  event.preventDefault();
  if (key === "ArrowUp" || key === "ArrowDown") {
    const origin = event.currentTarget;
    const direction = key === "ArrowUp" ? -1 : 1;
    let next: HTMLButtonElement | undefined;
    let nearestRow = Infinity;
    let nearestColumn = Infinity;
    for (const button of buttons) {
      const row = direction * (button.offsetTop - origin.offsetTop);
      if (row <= 0 || row > nearestRow) continue;
      const column = Math.abs(button.offsetLeft - origin.offsetLeft);
      if (row === nearestRow && column >= nearestColumn) continue;
      next = button;
      nearestRow = row;
      nearestColumn = column;
    }
    next?.focus();
    return;
  }
  const index = key === "Home" ? 0 : key === "End" ? buttons.length - 1 : current + (key === "ArrowLeft" ? -1 : 1);
  buttons[index]?.focus();
}
