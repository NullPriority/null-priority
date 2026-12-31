import { useEffect, useRef, useState } from "react";
import { deckProviderHint } from "./api";
import type { Draft } from "./duelDecks";
import styles from "./duel.module.css";

export function DuelImport({ value, onChange }: { value: Draft; onChange: (draft: Draft) => void }) {
  const [problem, setProblem] = useState("");
  const [reading, setReading] = useState(false);
  const generation = useRef(0);
  useEffect(() => () => { generation.current++; }, []);
  function update(fields: Partial<Draft>) {
    generation.current++;
    setProblem("");
    setReading(false);
    onChange({ ...value, ...fields });
  }
  async function read(file: File) {
    const ticket = ++generation.current;
    setProblem("");
    setReading(true);
    onChange({ ...value, text: "" });
    try {
      if (file.size > 400000) throw new Error("Choose a deck text file up to 100,000 characters.");
      const text = (await file.text()).replace(/^\uFEFF/, "").trim();
      if (ticket !== generation.current) return;
      if (!text || text.length > 100000 || text.includes("\u0000")) {
        throw new Error("Choose a non-empty plain text deck file up to 100,000 characters.");
      }
      update({ text, name: value.name || file.name.replace(/\.[^.]+$/, "").slice(0, 100) });
    } catch (e) {
      if (ticket === generation.current) setProblem(e instanceof Error ? e.message : "Couldn’t read that file.");
    } finally {
      if (ticket === generation.current) setReading(false);
    }
  }
  return <div className={styles.importer}>
    <div className={styles.switches} role="group" aria-label="Import method">
      <button type="button" aria-pressed={value.kind === "text"} onClick={() => update({ kind: "text" })}>Text or file</button>
      <button type="button" aria-pressed={value.kind === "link"} onClick={() => update({ kind: "link" })}>Public link</button>
    </div>
    {value.kind === "text" ? <>
      <label>Deck list
        <textarea value={value.text} onChange={e => update({ text: e.target.value })} maxLength={100000} rows={7}
          autoCapitalize="off" autoComplete="off" spellCheck={false}
          placeholder={"Commander:\n1 Sram, Senior Edificer\n\nMainboard:\n1 Bonesplitter\n…"} />
      </label>
      <label className={styles.upload}>Load a text file
        <input type="file" accept=".txt,.dec,.dek,text/plain" onChange={e => {
          const file = e.target.files?.[0];
          e.currentTarget.value = "";
          if (file) void read(file);
        }} />
      </label>
      {reading && <span role="status">Reading deck…</span>}
      {problem && <p role="alert">{problem}</p>}
    </> : <>
      <label>Public deck URL
        <input type="url" autoComplete="off" maxLength={500} value={value.link} placeholder="https://www.moxfield.com/decks/…"
          onChange={e => update({ link: e.target.value })} />
      </label>
      <p>{deckProviderHint} Use a public link anyone can open.</p>
    </>}
    <div className={styles.importNames}>
      <label>Commander
        <input type="text" autoComplete="off" placeholder="If not marked in the list" maxLength={200}
          value={value.commander} onChange={e => update({ commander: e.target.value })} />
      </label>
      <label>Deck name
        <input type="text" autoComplete="off" placeholder="Optional" maxLength={100}
          value={value.name} onChange={e => update({ name: e.target.value })} />
      </label>
    </div>
    <p>Use a complete Commander deck. This import is for this match only and won’t be published to Discover.</p>
  </div>;
}
