import { type CSSProperties, useId } from "react";
import type { LocalAiLevel } from "./api/types/rooms";
import styles from "./localAi.module.css";

export const defaultDifficulty: LocalAiLevel = 4;
const levels = [
  { level: 1, name: "Learner", detail: "Plays lands and builds a board." },
  { level: 2, name: "Standard", detail: "Weighs board strength and combat trades." },
  { level: 3, name: "Tactical", detail: "Adapts timing and targets to visible threats." },
  { level: 4, name: "Strategist", detail: "Plans moves and weighs counterattacks." },
  { level: 5, name: "Navigator", detail: "Weighs combat and short plans using the public board." },
] as const;

export function difficultyName(value: LocalAiLevel) {
  return levels[value - 1].name;
}

export function LocalAiDifficulty({ value, onChange, scope }: {
  value: LocalAiLevel;
  onChange: (level: LocalAiLevel) => void;
  scope: string;
}) {
  const id = useId();
  return <div className={styles.difficulty}>
    <div className={styles.levelHeading}>
      <label htmlFor={id}>AI difficulty</label>
      <span>{scope}</span>
    </div>
    <div className={styles.scale} style={{
      "--steps": levels.length,
      "--progress": ((value - 1) / (levels.length - 1) * 100) + "%",
    } as CSSProperties}>
      {levels.map(({ level, name }) => <span key={level} aria-hidden="true" data-active={value === level || undefined}>
        <b>{level}</b>{name}
      </span>)}
      <input id={id} type="range" min={1} max={levels.length} step={1} value={value}
        aria-valuetext={`${value} of ${levels.length} · ${difficultyName(value)}`} aria-describedby={id + "-detail"}
        onChange={event => onChange(levels[event.currentTarget.valueAsNumber - 1].level)} />
    </div>
    <p id={id + "-detail"}>
      {value === 5 && <><span className={styles.preview}>Preview</span>{" "}</>}
      {levels[value - 1].detail}
    </p>
  </div>;
}
