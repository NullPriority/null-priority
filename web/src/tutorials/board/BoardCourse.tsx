import {useState,useEffect,useRef} from "react";
import { errorMessage } from "../../api";
import {startPosition,topics,order,finished,type Topic} from "./positions";
import "./board.css";

export default function BoardCourse({guestId,onGame,onExit}:{
  guestId:string; onGame:(id:string,roomId?:string)=>void; onExit:()=>void;
}) {
  const [busy,setBusy]=useState<Topic>();
  const [error,setError]=useState("");
  const running=useRef<AbortController | null>(null);
  useEffect(()=>()=>running.current?.abort(),[]);
  async function start(key:Topic) {
    if(running.current)return;
    const controller=new AbortController();
    running.current=controller;
    setBusy(key);setError("");
    try {
      const game=await startPosition(key,controller.signal);
      if(!controller.signal.aborted)onGame(game.game_id,game.room_id);
    } catch(e) {
      if(!controller.signal.aborted)setError(errorMessage(e, "Couldn’t open this position."));
    } finally { running.current=null;setBusy(undefined); }
  }
  return <main className="academy-index" data-meridian-lobby="">
    <header><span>CHAPTER SELECT　 /　 COMMANDER</span><button onClick={onExit}>All tutorials</button></header>
    <h1>Read the battlefield</h1>
    <p>Take over a five-color deck against a practice opponent. Each chapter starts from a saved position. Replay any chapter without changing your decks.</p>
    {error&&<p role="alert">{error}</p>}
    <div className="academy-chapters">{order.map((key,i)=>
      <button key={key} data-chapter={key} onClick={()=>void start(key)} disabled={!!busy}>
        <span>{finished(guestId,key)?"✓":"0"+(i+1)}</span>
        <span><b>{topics[key][0]}</b><small>{topics[key][1]}</small></span>
        <strong>{busy===key?"Preparing…":"→"}</strong>
      </button>)}</div>
    <small>AI narration · Melanie, ElevenLabs. Use the speaker button to read at your own pace.</small>
  </main>;
}
