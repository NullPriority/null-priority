import {connectNarration} from "../tabletop/audio/output";
import {useLayoutEffect, useRef, useState, useSyncExternalStore} from "react";
import {getMix, subscribeMix} from "../tabletop/audio/mix";
import {nextPause, type CueTiming} from "./guideClock";
import guideTimings from "./guideTimings.json";
import "./narration.css";

const key = "np:lesson:narration:v1";
function preference() {
  try { return localStorage.getItem(key) !== "off"; } catch { return true; }
}

type Props = {
  cue?: string;
  onTime?: (time:number) => void;
  onComplete?: (cue:string, reason:"ended"|"skipped") => void;
  fallback?: "manual"|"auto";
};
type Status = "quiet"|"playing"|"blocked"|"missing"|"done";
const clocks: Record<string, CueTiming> = guideTimings;

export function Narration({cue, onTime, onComplete, fallback="manual"}: Props) {
  const mix = useSyncExternalStore(subscribeMix, getMix, getMix);
  const [enabled, set] = useState(preference);
  const [nonce, replay] = useState(0);
  const [state, status] = useState<Status>("quiet");
  const [speaking, speak] = useState(cue);
  const track = useRef<HTMLAudioElement | null>(null);
  const muted = mix.muted || !mix.master || !mix.voices || !enabled;
  const callbacks = useRef({onTime,onComplete,cue});
  const completed = useRef<string|undefined>(undefined);
  const stopAt = useRef(Infinity);
  const skip = useRef<() => void>(() => {});
  useLayoutEffect(()=>{callbacks.current={onTime,onComplete,cue};},[onTime,onComplete,cue]);
  useLayoutEffect(()=>{
    if (track.current) track.current.volume = .59 * (mix.master/100) * (mix.voices/100);
  },[mix.master,mix.voices]);

  useLayoutEffect(()=>{
    const sound=track.current;
    stopAt.current=Infinity;
    if (cue===speaking) return;
    completed.current=undefined;
    callbacks.current.onTime?.(0);
    if (cue && speaking && speaking!=="D2" && !muted && sound && !sound.paused && !sound.ended
      && clocks[speaking]) {
      stopAt.current=nextPause(clocks[speaking],sound.currentTime);
      return;
    }
    speak(cue);
  },[cue,speaking,muted]);

  useLayoutEffect(()=>{
    const clip=speaking;
    status("quiet");
    if (!clip) return;
    let current=true;
    let timer=0, tick=0, watchdog=0;
    let sound: HTMLAudioElement|undefined;
    let disconnect: (()=>void)|undefined;
    let reported=-1;
    const finish=(reason:"ended"|"skipped")=>{
      if (!current || completed.current===clip) return;
      clearTimeout(watchdog);
      cancelAnimationFrame(tick);
      sound?.pause();
      const next=callbacks.current;
      if (next.cue!==clip) { speak(next.cue); return; }
      completed.current=clip;
      status("done");
      next.onTime?.(Infinity);
      next.onComplete?.(clip,reason);
    };
    skip.current=()=>finish("skipped");
    if (completed.current===clip) { status("done"); return; }
    callbacks.current.onTime?.(0);
    const fail=(reason:"blocked"|"missing")=>{
      if(!current) return;
      clearTimeout(watchdog);
      cancelAnimationFrame(tick);
      sound?.pause();
      if (callbacks.current.cue!==clip) speak(callbacks.current.cue);
      else status(reason);
    };
    if (!muted) {
      const audio = new Audio();
      sound=audio;
      const levels = getMix();
      audio.volume = .59 * (levels.master/100) * (levels.voices/100);
      audio.preload = "auto";
      audio.src = "/meridian-audio/guide/" + encodeURIComponent(clip) + ".mp3?v=" + (clip === "C9" ? "toughness2" : "43da8f14");
      disconnect = connectNarration(audio);
      track.current = audio;
      const check=()=>{
        if (!current || audio.paused) return;
        if (callbacks.current.cue!==clip) {
          if (audio.currentTime >= stopAt.current) {finish("ended");return;}
        } else if(audio.currentTime-reported>=.05) {
          reported=audio.currentTime;
          callbacks.current.onTime?.(reported);
        }
        tick=requestAnimationFrame(check);
      };
      audio.onplaying=()=>{
        if(!current)return;
        clearTimeout(watchdog);
        status("playing");
        cancelAnimationFrame(tick);
        check();
      };
      audio.onwaiting=()=>{
        clearTimeout(watchdog);
        watchdog=window.setTimeout(()=>fail("missing"),6500);
      };
      audio.onended=()=>finish("ended");
      audio.onerror=()=>fail("missing");
      const play=()=>{
        watchdog=window.setTimeout(()=>fail("missing"),6500);
        void audio.play().catch(e=>fail(e.name==="NotAllowedError"?"blocked":"missing"));
      };
      timer=window.setTimeout(play,clip==="between"?650:100);
    }
    return ()=>{
      current=false;
      clearTimeout(timer);
      clearTimeout(watchdog);
      cancelAnimationFrame(tick);
      if(sound){
        sound.onended=sound.onerror=sound.onplaying=sound.onwaiting=null;
        sound.pause();
        disconnect?.();
        sound.removeAttribute("src");
        sound.load();
        track.current=null;
      }
    };
  },[speaking,nonce,muted]);

  const canSkip=Boolean(cue && speaking===cue && onComplete && state!=="done"
    && (muted || state==="blocked" || state==="missing"));
  useLayoutEffect(()=>{
    if(!canSkip || fallback!=="auto")return;
    const timer=window.setTimeout(()=>skip.current(),1200);
    return ()=>clearTimeout(timer);
  },[cue,canSkip,fallback]);
  const toggle=()=>{
    try { localStorage.setItem(key, enabled?"off":"on"); } catch { /* session only */ }
    set(!enabled);
  };
  const message = muted ? "Turn on narration and unmute Master and Characters to hear the lesson"
    : state==="missing" ? "Recording unavailable. The instructions are still on screen."
    : state==="blocked" ? "Play lesson audio" : "Replay instruction";
  return <div className="guide-voice" data-speaking={state==="playing"||undefined} data-narration={cue}>
    <button type="button" aria-label="Lesson narration" title={enabled?"Turn narration off":"Turn narration on"}
      aria-pressed={enabled} onClick={toggle}>
      <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 9h4l5-4v14l-5-4H3Z"/>
        {enabled&&!muted?<path d="M16 9a5 5 0 0 1 0 6m3-9a9 9 0 0 1 0 12"/>:<path d="m16 10 5 5m-5 0 5-5"/>}</svg>
    </button>
    <button type="button" title={message} aria-label={message}
      disabled={!cue || muted} onClick={()=>{
        if(state==="blocked" && track.current) {
          void track.current.play().catch(()=>status("blocked"));
        } else {
          completed.current=undefined;
          speak(cue);
          replay(i=>i+1);
        }
      }}>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        {state==="blocked"?<path d="m7 4 12 8-12 8Z"/>:<path d="M5 9a8 8 0 1 1 0 6M4 4v6h6"/>}</svg>
    </button>
    {canSkip && <button type="button" className="guide-next" onClick={()=>skip.current()}>Next</button>}
  </div>;
}
