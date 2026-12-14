export interface CueTiming {
  duration: number;
  words: { text: string; start: number; end: number }[];
}

export interface TimedFocus {
  word: string;
  selector: string;
  occurrence?: number;
  count?:number;
}

const tokens = (text: string) => text.toLocaleLowerCase("en").match(/[\p{L}\p{N}]+/gu) ?? [];

// Prefer the audio alignment to a fixed delay, even when a subsequent
// instruction is shorter or delivered at a different pace.
export function timedBeat(timing: CueTiming | undefined, seconds: number, events: TimedFocus[]) {
  if (!timing?.words.length || !Number.isFinite(seconds)) return;
  const script = timing.words.flatMap(w => tokens(w.text).map(word => ({ word, at: w.start })));
  let result: TimedFocus | undefined, time = -Infinity;
  for (const event of events) {
    const search = tokens(event.word);
    if (!search.length) continue;
    let n = 0;
    const match = script.find((s, i) => s.word === search[0]
      && search.every((w, j) => script[i+j]?.word === w) && ++n === (event.occurrence ?? 1));
    if (match && seconds + .12 >= match.at && match.at >= time) {
      result = event;
      time = match.at;
    }
  }
  return result;
}

export function timedFocus(timing: CueTiming | undefined, seconds: number, events: TimedFocus[]) {
  return timedBeat(timing,seconds,events)?.selector;
}

// An early click may overtake narration. Finish the current sentence, not
// the rest of a stale instruction. Keep the pause at the boundary short.
export function nextPause(timing: CueTiming | undefined, seconds: number) {
  if (!timing) return seconds;
  return timing.words.find((w, i) => w.end > seconds && (
    /[.?!][”’"']?$/.test(w.text) || (timing.words[i+1]?.start ?? w.end) - w.end > .50
  ))?.end ?? timing.duration;
}
