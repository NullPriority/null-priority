import { finished } from "./courseProgress";
import { useEffect } from "react";
import { preparePosition } from "./board/positions";
import styles from "./tutorial.module.css";

const courses = [
  { id: "gameplay", name: "Learn to play", tag: "Two duels · Three puzzles", figure: "keeper", art: "grove",
    summary: "Start with Goreclaw, try Kenrith’s five-color deck, then solve three puzzles." },
  { id: "editor", name: "Build a deck", tag: "Guided editor", figure: "goblin", art: "maple",
    summary: "Build a Goblin deck around Krenko. Sort cards by role, fix the mana balance and test your opening hand." },
  { id: "match", name: "Play your first match", tag: "Private table", figure: "drake", art: "storm",
    summary: "Choose a starter deck and play a full game against one or three Codex opponents. Requires Codex access." },
] as const;

export default function TutorialHub({ guestId, canPlayMatch }: { guestId: string; canPlayMatch?: boolean }) {
  useEffect(() => { preparePosition("duel"); }, []);
  return <section className={styles.hub} aria-label="Tutorials">
    <p>Start with a guided duel or jump into a match. Repeat lessons without changing your saved decks. Narration is AI-generated.</p>
    <div className={styles.courses}>{courses.map(({ id, name, tag, figure, art, summary }) =>
      <a key={id} href={"#/tutorials/" + id} className={styles.course} aria-label={name}>
        <div className={styles.cover} style={{backgroundImage: "url(/assets/table-surfaces/" + art + ".webp)"}}>
          <img alt="" src={"/assets/figures/" + figure + ".webp"} />
          <span>{id === "match" && canPlayMatch === false ? "Requires Codex access" :
            finished(guestId, id) ? "Completed ✓" : id === "match" ? "Full game" : id === "gameplay" ? "Live practice" : "7 stages"}</span>
        </div>
        <div className={styles.copy}><small>{tag}</small><h2>{name}</h2><p>{summary}</p>
          <strong>{id === "match" ? canPlayMatch === false ? "View requirements" : "Choose a deck" : finished(guestId, id) ? "Replay lesson" : "Begin lesson"} <span aria-hidden="true">→</span></strong></div>
      </a>)}</div>
    <a href="#">Back home</a>
  </section>;
}
