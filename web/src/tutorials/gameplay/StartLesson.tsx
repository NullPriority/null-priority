import { useEffect, useRef, useState } from "react";
import { request } from "../../api";
import "./liveLesson.css";

export default function StartLesson({onGame, onExit}: {
  onGame: (gameId:string,roomId?:string)=>void;
  onExit: ()=>void;
}) {
  const running = useRef<AbortController | null>(null);
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");
  useEffect(()=>()=>running.current?.abort(),[]);
  async function start(kind:"duel"|"table") {
    if (running.current) return;
    const controller = new AbortController();
    running.current = controller;
    setError(""); setPending(kind);
    try {
      const response = await request<{game_id:string;room_id:string}>("/api/v1/me/practice/learn/"+kind,{
        method:"POST",signal:controller.signal,
      });
      if (!controller.signal.aborted) onGame(response.game_id,response.room_id);
    } catch (reason) {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "The practice table couldn’t open.");
    } finally {
      if (!controller.signal.aborted) setPending("");
      running.current = null;
    }
  }
  return <main className="lesson-entry" data-meridian-lobby="">
    <header><span>Commander practice</span><button type="button" onClick={onExit}>← Tutorials</button></header>
    <h1>Learn to play</h1>
    <p>Learn with a green deck led by Goreclaw. For three turns, only the moves in the lesson are available. Your opponents play automatically. Take as long as you like.</p>
    <div className="lesson-tables">
      {(["duel","table"] as const).map(kind=><article key={kind}>
        <img src={"/assets/figures/"+(kind==="duel"?"keeper":"drake")+".webp"} alt=""/>
        <small>{kind==="duel"?"01 · One opponent":"02 · Three opponents"}</small>
        <h2>{kind==="duel"?"Your first duel":"Four-player table"}</h2>
        <p>{kind==="duel"?"Make mana, cast your commander and learn to attack and block. After your first block, keep playing the match or come back here.":"Practice the opening with three opponents. Learn when to pass, who to attack and how to keep a blocker ready."}</p>
        <button type="button" disabled={!!pending} onClick={()=>void start(kind)}>
          {pending===kind?"Preparing the table…":kind==="duel"?"Start guided duel":"Start four-player lesson"}
        </button>
      </article>)}
    </div>
    {pending && <p role="status">Checking the decks and shuffling your opening hand. This can take a moment.</p>}
    {error && <p role="alert">{error}</p>}
    <footer>Private practice · No Codex access needed · Resume from Practice</footer>
  </main>;
}
