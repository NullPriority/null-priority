import {connectNarration} from "../tabletop/audio/output";
import {useEffect, useRef, useState, useSyncExternalStore} from "react";
import {getMix, subscribeMix} from "../tabletop/audio/mix";
import "./narration.css";

const key = "np:lesson:narration:v1";
function preference() {
  try { return localStorage.getItem(key) !== "off"; } catch { return true; }
}

// Spoken hints are disposable. Only a new decision or an explicit replay
// can start one. A packet refresh must never restart a sentence.
export function Narration({cue, onTime}: {cue?:string; onTime?:(time:number)=>void}) {
  const mix = useSyncExternalStore(subscribeMix, getMix, getMix);
  const [enabled, set] = useState(preference);
  const [nonce, replay] = useState(0);
  const [state, status] = useState<"quiet"|"playing"|"blocked"|"missing">("quiet");
  const track = useRef<HTMLAudioElement | null>(null);
  const muted = mix.muted || !mix.master || !mix.voices;
  const onProgress = useRef(onTime);
  useEffect(()=>{onProgress.current = onTime;},[onTime]);
  useEffect(()=>{
    if (track.current) track.current.volume = .59 * (mix.master/100) * (mix.voices/100);
  },[mix.master,mix.voices]);
  useEffect(()=>{
    onProgress.current?.(0);
    status("quiet");
    if (!enabled || !cue || muted) return;
    const sound = new Audio();
    const levels = getMix();
    let current = true;
    sound.volume = .59 * (levels.master/100) * (levels.voices/100);
    sound.preload = "auto";
    sound.src = "/meridian-audio/guide/" + cue + ".mp3";
    const disconnect = connectNarration(sound);
    track.current = sound;
    sound.ontimeupdate=()=>{if(current)onProgress.current?.(sound.currentTime);};
    sound.onplaying=()=>{if(current)status("playing");};
    sound.onended=()=>{if(current){status("quiet");onProgress.current?.(Infinity);}};
    sound.onerror=()=>{if(current)status("missing");};
    const play=()=>void sound.play().catch(e=>{
      if(current)status(e.name==="NotAllowedError"?"blocked":"missing");
    });
    // Short transitions often carry intermediate packets. Do not speak
    // stale pass prompts while an action is still being acknowledged.
    const timer = window.setTimeout(play, cue==="between"?650:125);
    return ()=>{
      current=false;
      clearTimeout(timer);
      sound.onended=sound.onerror=sound.onplaying=sound.ontimeupdate=null;
      sound.pause();
      disconnect?.();
      sound.removeAttribute("src");
      sound.load();
      track.current=null;
    };
  },[cue,nonce,enabled,muted]);
  const toggle=()=>{
    try { localStorage.setItem(key, enabled?"off":"on"); } catch { /* session only */ }
    set(!enabled);
  };
  const message = muted ? "Unmute Master and Characters in Sound to hear the lesson"
    : state==="missing" ? "Recording unavailable. The instructions are still on screen."
    : state==="blocked" ? "Play lesson audio" : "Replay instruction";
  return <div className="guide-voice" data-speaking={state==="playing"||undefined} data-narration={cue}>
    <button type="button" aria-label="Lesson narration" title={enabled?"Turn narration off":"Turn narration on"}
      aria-pressed={enabled} onClick={toggle}>
      <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 9h4l5-4v14l-5-4H3Z"/>
        {enabled&&!muted?<path d="M16 9a5 5 0 0 1 0 6m3-9a9 9 0 0 1 0 12"/>:<path d="m16 10 5 5m-5 0 5-5"/>}</svg>
    </button>
    <button type="button" title={message} aria-label={message}
      disabled={!cue || !enabled || muted} onClick={()=>{
        if(state==="blocked" && track.current) {
          void track.current.play().catch(()=>status("blocked"));
        } else replay(i=>i+1);
      }}>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        {state==="blocked"?<path d="m7 4 12 8-12 8Z"/>:<path d="M5 9a8 8 0 1 1 0 6M4 4v6h6"/>}</svg>
    </button>
  </div>;
}
