import { useEffect, useRef, useState } from "react";
import { request } from "../../api";
import "./liveLesson.css";
import "../board/board.css";
import {finished as courseDone} from "../courseProgress";
import {finished,topics,puzzles,progress,preparePosition,type Topic} from "../board/positions";

export default function StartLesson({guestId,onGame, onExit}: {
  guestId:string;
  onGame: (gameId:string,roomId?:string)=>void;
  onExit: ()=>void;
}) {
  const running = useRef<AbortController | null>(null);
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    preparePosition("duel");
    void import("../../tabletop/scene/BoardCanvas").catch(() => {});
    return () => running.current?.abort();
  }, []);
  async function start(kind:"duel"|"table"|Topic) {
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
  const king=progress(guestId);
  const lessons=[
    {key:"duel",title:"Your first duel",info:"Make mana, cast creatures and attack with Goreclaw.",done:courseDone(guestId,"gameplay")},
    {key:king.resume,title:"Kenrith’s five-color duel",info:"Activate a planeswalker, compare keywords and explore attachments.",done:king.done},
    ...puzzles.map((key,i)=>({key,title:"Puzzle "+(i+1)+" · "+topics[key][0],
      info:topics[key][1].replace(/^Puzzle [0-9] · /,""),done:finished(guestId,key)}))
  ] as const;
  return <main className="academy-index" data-meridian-lobby="">
    <header><span>COMMANDER　 /　 {lessons.filter(l=>l.done).length} OF 5 COMPLETE</span><button onClick={onExit}>All tutorials</button></header>
    <h1>Learn to play</h1>
    <p>Play the lessons in order or pick any starting point. Replaying a lesson keeps your progress.</p>
    {error&&<p role="alert">{error}</p>}
    <div className="academy-chapters">{lessons.map(({key,title,info,done},i)=>
      <button key={key} type="button" data-course={i+1} disabled={!!pending} onClick={()=>void start(key)}
        aria-label={i===0?"Start guided duel":title}>
        <span>{done?"✓":"0"+(i+1)}</span>
        <span><b>{title}</b><small>{info}</small></span>
        <strong>{pending===key?"Preparing…":done?"Replay":i===1&&king.count?"Resume · "+king.count+"/4":"Start →"}</strong>
      </button>)}</div>
    <div className="academy-options"><a href="#/tutorials/board">Choose a chapter</a>
      <button type="button" disabled={!!pending} onClick={()=>void start("table")}>Start four-player lesson</button></div>
    <small>Private practice · AI narration · Progress is saved in this browser.</small>
  </main>;
}
