import type { World } from "../scene/worlds";
import type { Signal } from "./score";
import type { Instruments } from "./instruments";
import { fetchAudioBytes } from "./fetchAudioBytes.ts";

export interface MapRecording {
  world: World;
  title: string;
  release: string;
  tempo: number;
  sampleRate: number;
  parts: number[];
  lead: number;
}

// The optional recordings are mastered locally. No account, token, user
// library link or online generation API is involved at playback time.
export function validRecording(value: unknown, world:World): value is MapRecording {
  if (!value || typeof value !== "object") return false;
  const r = value as Partial<MapRecording>;
  return r.world === world && typeof r.title === "string" && !!r.title.trim() &&
    typeof r.release === "string" && /^[0-9a-f]{16}$/.test(r.release) &&
    typeof r.tempo === "number" && r.tempo >= 45 && r.tempo <= 220 &&
    r.sampleRate === 44100 && r.lead === 4410 &&
    Array.isArray(r.parts) && r.parts.length >= 2 && r.parts.length <= 48 &&
    r.parts.every(samples=>Number.isInteger(samples) && samples >= 44100 && samples <= 44100*24);
}

const partTimeoutMs = 12_000;
const intro = new Map<string, { bytes: Promise<ArrayBuffer>; controller: AbortController }>();
const partUrl = (track: MapRecording, index: number) =>
  "/assets/score/" + track.world + "/" + track.release + "/" + index + ".mp3";

async function loadPart(path: string, signal?: AbortSignal) {
  const bytes = await fetchAudioBytes(path, "Recording unavailable", { credentials: "omit", signal });
  if (!bytes.byteLength || bytes.byteLength > 1_200_000) throw Error("Invalid music part");
  return bytes;
}

// Keep at most the opening two compressed segments. AudioContext decoding
// detaches the input, so every reader receives its own copy.
export function warmIntro(track?: MapRecording) {
  // Playback fetches the next section as soon as the first one starts.
  // Only compete with the opening download for unusually short intros.
  const urls = track ? [partUrl(track, 0)] : [];
  if (track && track.parts[0] / track.sampleRate <= partTimeoutMs / 1000) urls.push(partUrl(track, 1));
  for (const [path, job] of intro) if (!urls.includes(path)) {
    intro.delete(path);
    job.controller.abort();
  }
  for (const path of urls) if (!intro.has(path)) {
    const controller = new AbortController();
    const bytes = loadPart(path, AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]));
    const job = { bytes, controller };
    intro.set(path, job);
    void bytes.catch(() => { if (intro.get(path) === job) intro.delete(path); });
  }
}

async function scorePart(track: MapRecording, index: number, signal: AbortSignal) {
  const path = partUrl(track, index);
  const ready = intro.get(path);
  if (ready) {
    const bytes = await ready.bytes.catch(() => null);
    if (bytes) return bytes.slice(0);
  }
  return loadPart(path, signal);
}

export const joinSeconds = .045;

export function sequenceWindow(recording: MapRecording, index:number, epoch:number, elapsedSamples:number) {
  const duration = recording.parts[index] / recording.sampleRate;
  const start = epoch + elapsedSamples / recording.sampleRate;
  return { start, end:start+duration, offset:recording.lead/recording.sampleRate,
    duration:duration+joinSeconds, next:(index+1)%recording.parts.length };
}

// A five-minute stereo file decoded as one AudioBuffer needs over 100 MiB.
// Decode just the current scene, with two short sections queued ahead.
// The extra samples at both ends are *the same* audio on adjacent parts.
// Linear gains sum to one, including across the last-to-first join.
export class RecordedScore {
  private readonly rack: Instruments;
  private readonly track: MapRecording;
  private readonly master: GainNode;
  private readonly live = new Set<AudioBufferSourceNode>();
  private readonly cancel = new AbortController();
  private timer?: ReturnType<typeof setTimeout>;
  private nextAccent = 0;

  constructor(rack: Instruments, track:MapRecording) {
    this.rack=rack;
    this.track=track;
    this.master=rack.ctx.createGain();
    this.master.connect(rack.recordedMusicBus());
  }

  start(when:number, failed:()=>void) {
    const {rack,track,cancel,master}=this;
    let epoch=when, elapsed=0, index=0;
    const next=async()=>{
      if(cancel.signal.aborted) return;
      const watchdog=setTimeout(()=>this.fail(failed),partTimeoutMs);
      try {
        const payload = await scorePart(track, index, cancel.signal);
        if(cancel.signal.aborted) return;
        if(!payload.byteLength || payload.byteLength>1_200_000) throw Error("Invalid music part");
        const audio=await rack.ctx.decodeAudioData(payload);
        if(cancel.signal.aborted) return;
        const now=rack.ctx.currentTime;
        if(elapsed===0) epoch=Math.max(epoch,now+.065);
        const window=sequenceWindow(track,index,epoch,elapsed);
        if(audio.duration < window.offset+window.duration-.001 || window.start<now) throw Error("Missed music part");
        const source=rack.ctx.createBufferSource();
        const level=rack.ctx.createGain();
        source.buffer=audio;
        source.connect(level).connect(master);
        const gain=level.gain;
        gain.setValueAtTime(0,window.start);
        gain.linearRampToValueAtTime(1,window.start+(elapsed ? joinSeconds : .5));
        gain.setValueAtTime(1,window.end);
        gain.linearRampToValueAtTime(0,window.end+joinSeconds);
        this.live.add(source);
        source.onended=()=>{
          this.live.delete(source);
          source.disconnect();
          level.disconnect();
          if(cancel.signal.aborted && !this.live.size)master.disconnect();
        };
        source.start(window.start,window.offset,window.duration);
        elapsed+=track.parts[index];
        index=window.next;
        // Work on the next section when this one starts, never in the
        // input handler. The audio clock owns the join during tab switches.
        this.timer=setTimeout(next,Math.max(0,(window.start-now)*1000));
      } catch {
        this.fail(failed);
      } finally {
        clearTimeout(watchdog);
      }
    };
    void next();
  }
  private fail(failed:()=>void) {
    if(this.cancel.signal.aborted) return;
    this.stop();
    failed();
  }
  respond(signal: Signal, at: number) {
    const t=at+signal.delay/1000;
    const beat=60/this.track.tempo;
    if(t<this.nextAccent || this.cancel.signal.aborted)return;
    const depth={strike:.58,break:.68,arrive:.83,cast:.88,mend:.91,turn:.93}[signal.kind];
    this.nextAccent=t+beat*2;
    this.rack.breathe(t,depth,beat);
  }
  stop() {
    if(this.cancel.signal.aborted)return;
    this.cancel.abort();
    clearTimeout(this.timer);
    const now=this.rack.ctx.currentTime;
    this.master.gain.setTargetAtTime(0,now,.085);
    for(const s of this.live)s.stop(now+.5);
    if(!this.live.size)this.master.disconnect();
  }
}
