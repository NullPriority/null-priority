import styles from "./tutorial.module.css";

const courses = [
  { id: "gameplay", name: "Learn to play", tag: "Duel to multiplayer", figure: "keeper", art: "grove",
    summary: "Play your first land, answer a spell and learn when to attack. Then read the threats at a four-player table." },
  { id: "editor", name: "Build a deck", tag: "Guided editor", figure: "goblin", art: "maple",
    summary: "Build a Goblin deck around Krenko. Sort cards by role, fix the mana balance and test your opening hand." },
  { id: "match", name: "Play your first match", tag: "Private table", figure: "drake", art: "storm",
    summary: "Choose a starter deck and play a full game against one or three Codex opponents. Requires Codex access." },
] as const;

const key = (id: string, course: string) => "np:tutorials:1:" + id + ":" + course;
export function complete(guestId: string, course: string) {
  try { localStorage.setItem(key(guestId, course), "done"); } catch { /* Storage is optional. */ }
}
function finished(guestId: string, course: string) {
  try { return localStorage.getItem(key(guestId, course)) === "done"; } catch { return false; }
}

export default function TutorialHub({ guestId }: { guestId: string }) {
  return <section className={styles.hub} aria-label="Tutorials">
    <p>Start with a guided lesson or jump into a match. You can repeat either lesson without changing your saved decks.</p>
    <div className={styles.courses}>{courses.map(({ id, name, tag, figure, art, summary }, i) =>
      <a key={id} href={"#/tutorials/" + id} className={styles.course} aria-label={name}>
        <div className={styles.cover} style={{backgroundImage: "url(/assets/table-surfaces/" + art + ".webp)"}}>
          <img alt="" src={"/assets/figures/" + figure + ".webp"} />
          <span>{i === 2 ? "Full game" : i === 0 ? "Live practice" : finished(guestId, id) ? "Completed ✓" : "7 stages"}</span>
        </div>
        <div className={styles.copy}><small>{tag}</small><h2>{name}</h2><p>{summary}</p>
          <strong>{i === 2 ? "Choose a deck" : finished(guestId, id) ? "Replay lesson" : "Begin lesson"} <span aria-hidden="true">→</span></strong></div>
      </a>)}</div>
    <a href="#">Back home</a>
  </section>;
}
