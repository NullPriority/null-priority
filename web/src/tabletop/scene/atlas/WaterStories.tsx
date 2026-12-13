import { memo, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import type { StoryProps, StoryEvent } from "./storyTypes";
import type { World } from "../worlds";
import s from "./waterStories.module.css";

import { range, timing, Shimmer, Ripple, Spray, metal } from "./waterStoryDetails";
import type { SceneId } from "./waterStoryDetails";
import { Departure, Triumph, type Theme } from "./WaterOutcomes";

// Scalar timing variables are inherited by specific pieces only. Nothing in this
// layer allocates a canvas, polls game state or requests a repaint of the table.
const action: Partial<Record<World, StoryEvent>> = {
  tide: "land",
  jade: "land",
  reef: "cast",
  lido: "cast",
  paper: "resolve",
  glacier: "resolve",
  voyage: "resolve",
};

// A new phase must not interrupt a half-finished reveal. Give the finite
// animation its own key and keep the unbroken background clock underneath.
export const WaterStories = memo(function WaterStories(props: StoryProps) {
  const { event, serial, id, world, focal } = props;
  const [cue, setCue] = useState<StoryProps>();
  const last = useRef({ world, t: -Infinity });
  const terminal = event === "victory" || event === "elimination";
  useLayoutEffect(() => {
    if (last.current.world !== world) {
      last.current = { world, t: -Infinity };
      setCue(undefined);
    }
    if (event === "idle") {
      last.current.t = -Infinity;
      setCue(undefined);
      return;
    }
    if (!terminal && event !== "edge" && event !== action[world]) return;
    const now = performance.now();
    if (!terminal && now - last.current.t < (event === "edge" ? 3950 : 10400)) return;
    last.current = { world, t: now };
    setCue({ event, serial, id, world, focal });
  }, [event, serial, id, world, terminal]);
  return (
    <g className={s.table} data-water-story={world} pointerEvents="none" aria-hidden="true">
      <Materials id={id} />
      <Background world={world} id={id} />
      {cue?.world === world && (
        <g
          key={cue.serial + "-" + cue.event}
          data-water-event={cue.event}
          className={cue.event === "victory" ? s.finale : cue.event === "elimination" ? s.farewell : s.story}
          onAnimationEnd={(e) => {
            if (e.currentTarget === e.target) setCue((current) => (current === cue ? undefined : current));
          }}
        >
          {cue.event === "victory" ? (
            <Triumph world={world} id={id} />
          ) : cue.event === "elimination" ? (
            <Departure world={world} id={id} focal={cue.focal} />
          ) : (
            <Feature world={world} id={id} />
          )}
        </g>
      )}
    </g>
  );
});

const Background = memo(function Background({ world, id }: Pick<StoryProps, "world" | "id">) {
  switch (world) {
    case "tide":
      return <Moonpool id={id} />;
    case "reef":
      return <Coral id={id} />;
    case "jade":
      return <Jade id={id} />;
    case "glacier":
      return <Glacier id={id} />;
    case "lido":
      return <Lido id={id} />;
    case "voyage":
      return <Harbor id={id} />;
    case "paper":
      return <Paper id={id} />;
    default:
      return null;
  }
});

function Feature({ world, id }: Theme) {
  switch (world) {
    case "tide":
      return <MoonTide id={id} />;
    case "reef":
      return <Shoal id={id} />;
    case "jade":
      return <Dragonfly id={id} />;
    case "glacier":
      return <IceBlossom id={id} />;
    case "lido":
      return <WaterRide id={id} />;
    case "voyage":
      return <Airship id={id} />;
    case "paper":
      return <Herons id={id} />;
    default:
      return null;
  }
}

function Glow({ name, c }: { name: string; c: string }) {
  return (
    <radialGradient id={name}>
      <stop stopColor={c} stopOpacity=".74" />
      <stop offset=".36" stopColor={c} stopOpacity=".29" />
      <stop offset="1" stopColor={c} stopOpacity="0" />
    </radialGradient>
  );
}
function Glints({ id, seed }: { id: string; seed: number }) {
  return (
    <g className={s.tideLine} style={timing(-seed * 0.071, 9 + seed / 47)}>
      <path
        fill={`url(#${id}-light)`}
        opacity=".48"
        d="M-640 24Q-430-36 -216 60 Q-65 135 87 48 T650 40 L650 46Q295 0 91 57 Q-65 140-218 63 T-640 38Z"
      />
      <path
        d="M-600 13 Q-426-16-229 56 T130 43 T673 41 M-343 32 Q-101 149 65 58 T420 17"
        stroke="#9cf4fb"
        fill="none"
        strokeWidth="1.3"
        opacity=".31"
      />
    </g>
  );
}
function Caustics({ id }: { id: string }) {
  return (
    <>
      <defs>
        <linearGradient id={id + "-light"}>
          <stop stopColor="#8afff4" stopOpacity="0" />
          <stop offset=".5" stopColor="#93fff0" stopOpacity=".48" />
          <stop offset="1" stopColor="#a8d7ff" stopOpacity="0" />
        </linearGradient>
      </defs>
      {[
        [700, 136, 0.82],
        [865, 351, 1.06],
        [687, 604, -0.76],
        [903, 755, 1.15],
      ].map(([x, y, scale], i) => (
        <g key={i} transform={`translate(${x} ${y}) scale(${scale} .61)`} opacity=".7">
          <Glints id={id} seed={i * 31} />
        </g>
      ))}
    </>
  );
}

const Materials = memo(function Materials({ id }: SceneId) {
  return (
    <defs>
      <linearGradient id={id + "-gilt"} x1=".05" x2=".36" y1="0" y2="1">
        <stop stopColor="#45231e" />
        <stop offset=".18" stopColor="#cc8a46" />
        <stop offset=".35" stopColor="#ffedb2" />
        <stop offset=".47" stopColor="#a55b28" />
        <stop offset=".6" stopColor="#f7cc7b" />
        <stop offset=".75" stopColor="#9d5e2e" />
        <stop offset=".9" stopColor="#583328" />
        <stop offset="1" stopColor="#e8b771" />
      </linearGradient>
      <linearGradient id={id + "-shell"} x1=".05" x2=".78" y1=".1" y2="1">
        <stop stopColor="#ffefc5" />
        <stop offset=".23" stopColor="#fdffff" />
        <stop offset=".45" stopColor="#a1d4d2" />
        <stop offset=".66" stopColor="#4e7b85" />
        <stop offset=".82" stopColor="#92b6b2" />
        <stop offset="1" stopColor="#2f495d" />
      </linearGradient>
      <linearGradient id={id + "-lagoon"} x1="0" x2=".26" y1="0" y2="1">
        <stop stopColor="#e6ffff" />
        <stop offset=".16" stopColor="#75eff0" />
        <stop offset=".35" stopColor="#29a2aa" />
        <stop offset=".64" stopColor="#0d465e" />
        <stop offset=".86" stopColor="#102032" />
        <stop offset="1" stopColor="#4ba5a9" />
      </linearGradient>
      <linearGradient id={id + "-indigo"} x1="0" x2=".34" y1=".1" y2=".96">
        <stop stopColor="#7886ba" />
        <stop offset=".32" stopColor="#344a6c" />
        <stop offset=".64" stopColor="#0c1b31" />
        <stop offset=".82" stopColor="#40344b" />
        <stop offset="1" stopColor="#15282f" />
      </linearGradient>
      <radialGradient id={id + "-stone"} cx=".31" cy=".22" r=".78">
        <stop stopColor="#f5ffdc" />
        <stop offset=".22" stopColor="#8efafa" />
        <stop offset=".54" stopColor="#199cbd" />
        <stop offset=".88" stopColor="#173451" />
        <stop offset="1" stopColor="#79e6e6" />
      </radialGradient>
      <Glow name={id + "-lightPool"} c="#59f7ed" />
      <Glow name={id + "-halo"} c="#ffcf7d" />
      <g id={id + "-pendant"}>
        <path
          d="M0-58Q5-30 29-14Q45 8 0 62Q-45 8-29-14Q-5-30 0-58Z"
          fill="#061d2d"
          opacity=".55"
          transform="translate(3 8)"
        />
        <path d="M0-63Q5-35 29-18Q45 3 0 57Q-45 3-29-18Q-5-35 0-63Z" fill={metal(id, "gilt")} />
        <path d="M0-49Q9-26 27-11Q30 13 0 45Q-30 13-27-11Q-9-26 0-49Z" fill={metal(id, "indigo")} />
        {[-1, 1].map((side) => (
          <g key={side} transform={"scale(" + side + " 1)"}>
            <path d="M3-27Q19-13 19 0Q19 18 4 23Q19 6 9-4Q21-4 3-27" fill={metal(id, "shell")} />
            <path
              d="M0 29C7 15 25 21 23-4C26 9 18 25 0 36M0-44Q14-21 30-12"
              fill="none"
              stroke="#e6ac50"
              strokeWidth="1.6"
            />
          </g>
        ))}
        <path d="M0-23L13-1L0 23L-13-1Z" fill={metal(id, "stone")} stroke="#f8cd82" strokeWidth="1.4" />
        <path d="M0-20L-10-1L-2 4Z" fill="#f8ffff" opacity=".7" />
      </g>
    </defs>
  );
});

// The moonstone shelves and reeds are lit scene geometry in DriftingStone.
// Only refracted light and the event-driven ripple pass live on this layer.
function Moonpool({ id }: SceneId) {
  return (
    <>
      <defs>
        <Glow name={id + "-blue"} c="#62fff2" />
        <Glow name={id + "-moon"} c="#ffeba9" />
      </defs>
      <Caustics id={id} />
      <ellipse cx="800" cy="493" rx="398" ry="257" opacity=".115" fill={metal(id, "blue")} />
    </>
  );
}
function MoonTide({ id }: SceneId) {
  return (
    <g className={s.reveal}>
      <g transform="translate(800 493) scale(1 .955)">
        <g className={s.lunarArc}>
          <path
            d="M-249 0A249 249 0 0 0 -53 243"
            fill="none"
            stroke="#83fff4"
            strokeWidth="4"
            opacity=".55"
            strokeDasharray="3 9"
          />
          <path d="M-249 0A249 249 0 0 0 -53 243" fill="none" stroke="#fbdc93" strokeWidth="1.8" />
          <ellipse cy="243" cx="-53" rx="44" ry="46" fill={`url(#${id}-moon)`} />
          <path d="M-53 216L-49 238L-32 243L-49 247L-53 270L-57 247L-75 243L-57 238Z" fill="#fff8df" />
        </g>
      </g>
      {[-1, 1].map((side) => (
        <g key={side} transform={side === 1 ? "translate(1600 0) scale(-1 1)" : undefined}>
          {[180, 485, 816].map((y, i) => (
            <g key={y} transform={`translate(89 ${y})`}>
              <ellipse className={s.moonlight} style={timing((2 - i) * 0.31)} rx="157" ry="147" fill={`url(#${id}-blue)`} />
              <Ripple x={0} y={2} delay={0.24 * (2 - i)} r={118} />
            </g>
          ))}
          {range(5).map((i) => (
            <g key={i} transform={`translate(${102 + i * 22} ${760 - i * 69})`}>
              <g className={s.wishes} style={timing(i * 0.198)}>
                <ellipse rx="38" ry="58" fill={`url(#${id}-moon)`} />
                <path d="M0-16Q-21 8 0 15Q22 8 0-16Z" fill={metal(id, "gilt")} />
                <circle r="5" fill="white" />
                <path d="M-2 19Q-9 32-1 74L2 17" fill="#b5f9fd" opacity=".52" />
              </g>
            </g>
          ))}
        </g>
      ))}
    </g>
  );
}

function Coral({ id }: SceneId) {
  return (
    <>
      <defs>
        <Glow name={id + "-aqua"} c="#56ffe7" />
        <linearGradient id={id + "-fin"} x2="0" y2="1">
          <stop stopColor="#74f6f8" />
          <stop offset=".23" stopColor="#2388a8" />
          <stop offset="1" stopColor="#10224d" />
        </linearGradient>
        <g id={id + "-tang"}>
          <path d="M-7 2Q-20-1-31-14Q-28 0-20 2L-24 13L-11 4Z" fill={metal(id, "gilt")} />
          <path d="M-16 1C-9-16 9-12 21 1Q9 10-16 1Z" fill={metal(id, "gilt")} />
          <path d="M-13 1Q2-5 17 2L4 5L-7 7Z" fill={metal(id, "shell")} />
          <path d="M-5-6L-17-13L3-9L8-4Z M-1 3L-11 11L6 4Z" fill="#e09753" opacity=".82" />
          <circle cx="12" cy="-2" r="1.74" fill="#1d1821" />
          <circle cx="11.5" cy="-2.5" r=".61" fill="#fee3ac" />
        </g>
        <g id={id + "-bubbles"} fill="none" stroke="#aff8f5">
          {range(7).map((i) => (
            <g key={i} transform={`translate(${(i * 31) % 53} ${i * 21}) scale(${1 + (i % 3)})`}>
              <circle r="3.75" opacity=".53" />
              <path d="M-2.4-1A2.8 2.8 0 0 1 1-2.5" stroke="#efffff" />
            </g>
          ))}
        </g>
      </defs>
      <Caustics id={id} />
      {[0, 1].map((side) => (
        <g key={side} transform={side ? "translate(1600 0) scale(-1 1)" : undefined}>
          {range(4).map((i) => (
            <g key={i} transform={`translate(${18 + ((i * 47) % 93)} ${i * 220 + 197})`}>
              <use href={"#" + id + "-bubbles"} className={s.bubbles} style={timing(-i * 1.46 - side * 2, 7 + i)} />
            </g>
          ))}
        </g>
      ))}
      <g transform="translate(1370 363)">
        <g className={s.patrol}>
          <ellipse rx="107" ry="49" fill="#012136" opacity=".36" cy="24" />
          <g transform="rotate(-111) scale(1.24)">
            <path className={s.whip} d="M-16-2Q-60-18-114 6Q-65-12-16 3Z" fill="#61a3b9" />
            {[-1, 1].map((k) => (
              <g key={k} transform={"scale(1 " + k + ")"}>
                <g className={s.fin}>
                  <path
                    d="M31 2Q18 22-33 90Q-48 101-32 75Q-20 57-33 37L-35 18Q-34 8-50 4Z"
                    fill={`url(#${id}-fin)`}
                    stroke="#90efef"
                    strokeWidth="1.7"
                  />
                  <path d="M-32 16Q-8 39-31 80L19 12Z" fill={metal(id, "indigo")} />
                  <path d="M26 4Q4 24-33 84Q-6 56 26 4ZM18 7Q5 24-9 41L-24 66Q-1 19 18 7Z" fill="#fff5b2" opacity=".55" />
                  <path
                    d="M-27 12Q-9 17-22 39M-16 14Q-8 17-10 27M-4 10Q2 14-2 19"
                    stroke="#80f8f5"
                    strokeWidth="1.4"
                    fill="none"
                  />
                  {[0, 1, 2, 3, 4].map((i) => (
                    <circle key={i} cx={6 - i * 6} cy={14 + i * 9} r={3 - i * 0.35} fill="#a3f9f9" />
                  ))}
                </g>
              </g>
            ))}
            <path
              d="M35-9Q25-7 46-24L22-17Q-10-10-45-1Q-9 12 23 16L47 24Q27 8 35 9Z"
              fill={metal(id, "lagoon")}
              stroke="#80dfe0"
            />
            <path d="M18-9Q10 0-31 0Q6 7 22 6Z" fill="#2a7496" />
            {[11, -11].map((y) => (
              <circle key={y} cx="24" cy={y} r="3.5" fill="#e4ffc0" />
            ))}
          </g>
        </g>
      </g>
    </>
  );
}
function Shoal({ id }: SceneId) {
  return (
    <g className={s.reveal}>
      {[0, 1].map((side) => (
        <g key={side} transform={side ? "translate(1600 910) scale(-1 1)" : "translate(0 415)"}>
          {range(side ? 9 : 5).map((i) => (
            <g key={i} transform={`translate(${-i * 9} ${-i * 17}) scale(${1.12 - (i % 3) * 0.09})`}>
              <g className={s.fishRace} style={timing(i * 0.118)}>
                <ellipse fill={`url(#${id}-aqua)`} rx="64" ry="12" opacity=".47" />
                <use href={"#" + id + "-tang"} className={s.tang} />
              </g>
            </g>
          ))}
        </g>
      ))}
    </g>
  );
}

function Jade({ id }: SceneId) {
  return (
    <>
      <defs>
        <Glow name={id + "-jade"} c="#68ffb1" />
        <linearGradient id={id + "-falls"} x2="0" y2="1">
          <stop stopColor="#bdffcf" stopOpacity=".1" />
          <stop offset=".7" stopColor="#4ec2b2" stopOpacity=".77" />
          <stop offset="1" stopColor="#f4ffdf" stopOpacity=".92" />
        </linearGradient>
        <g id={id + "-cane"} strokeLinecap="round">
          <path d="M0 55Q-6-140 66-287" fill="none" stroke="#143629" strokeWidth="14" />
          <path d="M0 55Q-6-140 66-287" fill="none" stroke="#708f48" strokeWidth="7" strokeDasharray="55 3" />
          <path d="M4 55Q-2-140 70-287" fill="none" stroke="#c3df79" strokeWidth="2" />
          {range(4).map((i) => (
            <g
              key={i}
              transform={`translate(${i * i * 3 + 10} ${-70 - i * 55}) rotate(${i % 2 ? 14 : -18})`}
              fill={metal(id, i % 2 ? "lagoon" : "shell")}
            >
              <path
                d="M0 0Q39-28 106 13Q43-8 0 0M42-4Q81 9 79 62Q49 24 42-4M29-6Q65-50 96-26Q68-29 29-6M0 0Q26 20 32 61Q0 34 0 0"
                stroke="#1b5b47"
                strokeWidth=".62"
              />
              <path d="M42-4L76 54 M31-7Q59-32 85-28 M0 0Q12 14 26 49" stroke="#deec90" fill="none" />
            </g>
          ))}
        </g>
      </defs>
      {[0, 1].map((side) => (
        <g key={side} transform={side ? "translate(1600 0) scale(-1 1)" : undefined}>
          {[220, 529, 861].map((y, i) => (
            <g key={i} transform={`translate(${18 + i * 24} ${y - side * 58})`}>
              <path d="M-11-193Q28-220 49-183Q63-129 48 0L-13 5Z" fill={`url(#${id}-falls)`} />
              <ellipse cy="-3" cx="18" rx="116" ry="80" fill={`url(#${id}-jade)`} opacity=".5" />
              <g transform="translate(15 -186)">
                {range(4).map((j) => (
                  <path
                    key={j}
                    className={s.cascade}
                    style={timing(-j * 0.31, 0.84 + j * 0.12)}
                    d={`M${j * 14 - 18} 0Q${j * 14 + 5} 34 ${j * 14 - 16} 181`}
                    strokeWidth={j + 1.3}
                    stroke="#e1fff2"
                    fill="none"
                    pathLength="100"
                    strokeDasharray="15 10 7 16 3 21 14 14"
                  />
                ))}
              </g>
              <g className={s.froth} style={timing(-i * 0.67)}>
                {range(12).map((n) => (
                  <ellipse
                    key={n}
                    cx={n * 6 - 16}
                    cy={-4 - 6 * Math.sin(n * 2)}
                    rx={6 + (n % 6)}
                    ry={4 + (n % 4)}
                    fill="#caffdd"
                    opacity=".75"
                  />
                ))}
              </g>
              <path d="M-22 10Q20 25 64 6M-34 18Q19 38 79 13" fill="none" stroke="#baffee" strokeWidth="2" />
            </g>
          ))}
          <g transform={"translate(-10 " + (side ? 817 : 499) + ")"}>
            <use href={"#" + id + "-cane"} className={s.cane} style={timing(-side * 3)} />
          </g>
        </g>
      ))}
    </>
  );
}
function Dragonfly({ id }: SceneId) {
  return (
    <g className={s.reveal}>
      <Ripple x={1470} y={778} r={95} />
      <Ripple x={1254} y={595} r={139} delay={1.95} />
      <Ripple x={906} y={406} r={84} delay={3.09} />
      <Ripple x={742} y={409} r={55} delay={3.36} />
      <g className={s.darter}>
        <ellipse rx="95" ry="82" fill={`url(#${id}-jade)`} opacity=".73" />
        {[-1, 1].map((sign) => (
          <g key={sign} transform={"scale(" + sign + " 1)"}>
            <g className={s.wings}>
              <path
                d="M0-4Q24-28 64-19Q60-2 0-4 M2 1Q28 2 52 22Q26 26 2 1Z"
                fill={metal(id, "shell")}
                fillOpacity=".81"
                stroke="#ffcf77"
                strokeWidth="1.2"
              />
              <path d="M1-4L57-16L38-7M0 2L49 19L32 17" fill="none" stroke="#cfdba5" />
            </g>
          </g>
        ))}
        <path d="M0 46Q-7 27-4-11L5-11Q5 20 0 46" fill={metal(id, "lagoon")} stroke="#ffd574" strokeWidth="1.4" />
        <path d="M-3 5H4M-3 14H4M-2 23H3M-2 31H2" stroke="#ffe699" />
        <circle cy="-13" r="9" fill={metal(id, "stone")} stroke="#ffdc73" strokeWidth="2" />
        {[-5, 5].map((x) => (
          <circle key={x} cx={x} cy="-16" r="3.6" fill="#d0ff90" />
        ))}
      </g>
    </g>
  );
}

// Water threaded through a ring of ceremonial plunge pools. The material
// and the horizontal highlights share the direction of each rising jet.
function Lido({ id }: SceneId) {
  return (
    <>
      <defs>
        <linearGradient id={id + "-flume"} x1="0" y1="0" x2=".23" y2="1">
          <stop stopColor="#ccffff" stopOpacity=".13" />
          <stop offset=".43" stopColor="#e8fff1" stopOpacity=".74" />
          <stop offset="1" stopColor="#57d5f5" stopOpacity="0" />
        </linearGradient>
        <g id={id + "-spout"}>
          <path d="M-70 28Q-69-42 0-100Q68-42 70 28L46 17Q34-40 0-52Q-34-40-46 17Z" fill={metal(id, "gilt")} />
          <path d="M-61 21Q-60-38 0-88Q60-38 61 21L50 15Q35-48 0-64Q-35-48-50 15Z" fill={metal(id, "shell")} />
          {[-1, 1].map((sign) => (
            <g key={sign} transform={"scale(" + sign + " 1)"}>
              <path d="M0 -90Q62-60 72-12Q43-32 0-90Z" fill={metal(id, "indigo")} />
              <path d="M1-87Q44-55 69-18Q26-61 1-87Z" fill={metal(id, "gilt")} />
              <path d="M32 12C49-13 76-2 72 21Q58 43 37 29Q77 27 60 13C48 2 52 31 37 19Z" fill={metal(id, "gilt")} />
            </g>
          ))}
          <use href={"#" + id + "-pendant"} transform="translate(0 -73) scale(.56)" />
        </g>
        <g id={id + "-vase"}>
          <path d="M-63-51Q-38-31-41-13L-65 27Q-51 58 0 61Q51 58 65 27L41-13Q38-31 63-51Z" fill={metal(id, "gilt")} />
          <path d="M-51-40Q-32-13-58 20Q0 90 58 20Q32-13 51-40Z" fill={metal(id, "shell")} />
          <path d="M-52 20Q0 38 52 20Q0 71-52 20ZM-53-32Q0-21 53-32L44-18Q0-4-44-18" fill={metal(id, "lagoon")} />
          <ellipse cy="-49" rx="61" ry="16" fill={metal(id, "gilt")} />
          <ellipse cy="-51" rx="55" ry="11" fill="#022738" />
          <path d="M-47-45Q-29-62 12-51Q78-52 44-12Q59-41-47-45" fill="#86ffed" />
          <use href={"#" + id + "-pendant"} transform="translate(0 8) scale(.65)" />
        </g>
      </defs>
      <Caustics id={id} />
      {[0, 1].map((side) => (
        <g key={side} transform={side ? "translate(1600 0) scale(-1 1)" : undefined}>
          {[
            [61, 201],
            [83, 487],
            [56, 791],
          ].map(([x, y], i) => (
            <g key={i} transform={`translate(${x + side * 19} ${y + side * 28}) scale(${0.76 + i * 0.063})`}>
              <use href={"#" + id + "-spout"} />
              <g transform="translate(0 -29)">
                <path d="M-26-15 Q-3-38 26-15Q36 29 22 137Q0 151-34 147Q-14 39-26-15Z" fill={metal(id, "flume")} />
                <path
                  d="M-22-2Q-20 17-30 122 M-12 0Q-6 34-13 134 M4-1Q14 51 6 140 M19 1Q35 27 21 122"
                  pathLength="320"
                  fill="none"
                  stroke="#e9fff9"
                  strokeWidth="3.4"
                  strokeLinecap="round"
                  strokeDasharray="22 9 5 11 14 19"
                  opacity=".72"
                  className={s.flume}
                  style={timing(-side * 0.5 - i * 0.61)}
                />
              </g>
              <g transform="translate(0 96)">
                <ellipse rx="112" ry="81" fill={metal(id, "lightPool")} className={s.poolShine} style={timing(-i * 2.25)} />
                <g className={s.froth}>
                  {range(8).map((k) => (
                    <ellipse
                      key={k}
                      cx={k * 9 - 31}
                      cy={6 * Math.cos(k * 7)}
                      rx="12"
                      ry={k % 2 ? 3 : 8}
                      fill="#ddffff"
                      opacity=".65"
                    />
                  ))}
                </g>
                <path d="M-68 12Q1 45 53 5M-43 21Q6 50 69 13" stroke="#ecffff" fill="none" strokeWidth="2.1" />
              </g>
            </g>
          ))}
        </g>
      ))}
    </>
  );
}
function WaterRide({ id }: SceneId) {
  return (
    <g className={s.reveal}>
      {[0, 1].map((side) => (
        <g key={side} transform={side ? "translate(1600 0) scale(-1 1)" : undefined}>
          <g transform={"translate(0 " + (side ? -38 : 40) + ")"}>
            {range(5).map((i) => (
              <path
                key={i}
                className={s.vapor}
                style={timing(i * 0.068 + side * 0.34)}
                d={`M74 554 Q${322 + i * 29} ${-180 + i * 31} 724 ${510 + i * 28}`}
                fill="none"
                stroke={i % 2 ? "#47e9da" : "#b7faf8"}
                pathLength="100"
                strokeWidth={i === 2 ? 10 : 3.25}
                strokeLinecap="round"
              />
            ))}
          </g>
          <Ripple x={728} y={609} r={112} delay={1.74 + side * 0.32} />
          <Spray x={728} y={609} delay={1.82 + side * 0.32} />
          <ellipse
            className={s.moonlight}
            style={timing(1.62 + side * 0.32, 2.2)}
            cx="719"
            cy="617"
            rx="116"
            ry="74"
            fill={metal(id, "lightPool")}
          />
        </g>
      ))}
    </g>
  );
}
function Glacier({ id }: SceneId) {
  return (
    <>
      <defs>
        <Glow name={id + "-polar"} c="#6addff" />
        <linearGradient id={id + "-aurora"} x1="0" x2="1" y1="0" y2=".12">
          <stop stopColor="#90bcff" stopOpacity="0" />
          <stop offset=".21" stopColor="#9b84fb" />
          <stop offset=".53" stopColor="#72ffd5" />
          <stop offset=".78" stopColor="#41e8d2" />
          <stop offset="1" stopColor="#72e2f5" stopOpacity="0" />
        </linearGradient>
        <linearGradient id={id + "-druse"} x1="0" x2="1" y1="0" y2="0">
          <stop stopColor="#083267" />
          <stop offset=".35" stopColor="#41b1d1" />
          <stop offset=".54" stopColor="#d1fffc" />
          <stop offset=".56" stopColor="#64dec9" />
          <stop offset=".93" stopColor="#1866a1" />
        </linearGradient>
        <g id={id + "-ice"}>
          <path d="M-14 0L-20-93L-5-144L17-97L13 0Z" fill={`url(#${id}-druse)`} stroke="#8efcff" />
          <path d="M-20-93L-5-144L-3-75Z" fill={metal(id, "shell")} />
          <path d="M-3-75L-5-144L17-97Z" fill={metal(id, "lagoon")} />
          <path
            d="M-15-56L-3-77L12-84L9-46L-4-3L-5-49Z M-13-32L-2-48L7-33L12-6Z"
            fill={metal(id, "indigo")}
            opacity=".44"
          />
          <path
            d="M-10-84L-12-27L-7-24M-4-48L13-74M-2-33L14-46"
            stroke="#cdeeff"
            strokeWidth=".77"
            opacity=".73"
            fill="none"
          />
          <path d="M-20-93L-3-75L17-97 M-3-75L0-3 M-5-144L-3-75" fill="none" stroke="#f5fcff" strokeWidth=".96" />
        </g>
        <path id={id + "-curtain"} d="M-205 88Q144 39 388 141T845 144T1390 132T1870 100L1870-21H-205Z" />
        <path
          id={id + "-veil"}
          d="M-205 88Q144 39 388 141T845 144T1390 132T1870 100Q1475-57 1240 23T770 22T319 18T-205-22Z"
        />
        <g id={id + "-snow"}>
          {range(24).map((i) => (
            <circle key={i} cx={(137 * i) % 877} cy={(193 * i) % 1030} r={0.65 + (i % 3)} fill="#f4ffff" />
          ))}
        </g>
      </defs>
      <g className={s.polarLights}>
        {range(5).map((i) => (
          <use
            key={i}
            href={"#" + id + "-curtain"}
            transform={`translate(0 ${i * 13 - 4})`}
            stroke={`url(#${id}-aurora)`}
            strokeWidth={i === 1 ? 4 : 1.3}
            fill={`url(#${id}-aurora)`}
            opacity={i === 1 ? 0.31 : 0.077}
          />
        ))}
      </g>
      {[0, 1].map((side) => (
        <g key={side} transform={"translate(" + (side ? 743 : -21) + " -89)"}>
          <g className={s.snow} style={timing(-side * 6)}>
            <use href={"#" + id + "-snow"} />
            <use href={"#" + id + "-snow"} y="-1030" />
            <use href={"#" + id + "-snow"} y="1030" />
          </g>
        </g>
      ))}
      {range(8).map((i) => (
        <Shimmer key={i} x={81 + (i % 2) * 1416} y={87 + 117 * i} scale={1.53} delay={-i * 1.235} />
      ))}
    </>
  );
}
function IceBlossom({ id }: SceneId) {
  return (
    <g className={s.reveal}>
      <g className={s.polarVeil}>
        <use href={"#" + id + "-veil"} fill={`url(#${id}-aurora)`} stroke={`url(#${id}-aurora)`} strokeWidth="3" />
      </g>
      {[-1, 1].map((k) => (
        <g key={k} transform={k === 1 ? "translate(1600 0) scale(-1 1)" : undefined}>
          <path
            className={s.crackle}
            d="M17 777L132 751L210 701L229 669L207 659L260 558L217 497L302 365L270 268L356 142L349 77"
            pathLength="1"
            stroke="#9efbfe"
            strokeWidth="3"
            fill="none"
          />
          {range(7).map((i) => (
            <g
              key={i}
              transform={`translate(${74 + i * 12} ${745 - i * 103}) rotate(${50 + i * 5}) scale(${i % 2 ? 0.62 : 1})`}
            >
              <g className={s.crystal} style={timing(i * 0.19)}>
                <ellipse cy="-70" rx="70" ry="119" fill={`url(#${id}-polar)`} />
                <use href={"#" + id + "-ice"} />
                <use href={"#" + id + "-ice"} transform="rotate(21) scale(.67)" />
                <use href={"#" + id + "-ice"} transform="rotate(-24) scale(.72)" />
                <path d="M-5-169L-1-148L13-144L-2-140L-5-120L-8-140L-23-144L-8-148Z" fill="#f7ffff" />
              </g>
            </g>
          ))}
        </g>
      ))}
    </g>
  );
}

function Paper({ id }: SceneId) {
  return (
    <>
      <defs>
        <linearGradient id={id + "-surf"} gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="-63" y2="173">
          <stop stopColor="#a6decd" />
          <stop offset=".18" stopColor="#4e8c94" />
          <stop offset=".51" stopColor="#15344d" />
          <stop offset=".56" stopColor="#28526d" />
          <stop offset=".83" stopColor="#254761" stopOpacity=".78" />
          <stop offset="1" stopColor="#264b60" stopOpacity="0" />
        </linearGradient>
        <g id={id + "-crest"} fill="none" strokeLinecap="round">
          <path
            d="M-130 184Q-106 137-73 97 Q14 44 40-36 C61-101 143-100 146-51 C125-68 94-28 97 3 Q104 65 163 82Q200 104 202 131Q163 113 132 121Q64 147 77 197L-130 197Z"
            fill={`url(#${id}-surf)`}
          />
          <path
            d="M-85 115Q7 69 40-36C61-101 143-100 146-51C125-68 94-28 97 3Q104 65 163 82Q195 103 202 131M156 91Q179 101 179 113"
            stroke={metal(id, "shell")}
            strokeWidth="3"
          />
          <path
            d="M-60 153Q8 83 18 113T91 114Q131 86 172 119M-68 141Q-17 88 27 108T72 109"
            stroke="#8ad4d9"
            strokeWidth="1.6"
            opacity=".74"
          />
          <path
            d="M-39 92Q42 39 53-37Q82-106 145-51M-15 95Q47 60 65-31Q84-73 129-60M13 97Q63 64 73-20Q81-46 98-50M42 92Q73 72 76 26"
            stroke="#8ad4d9"
            strokeWidth="2"
          />
          <path
            d="M21 13Q56-116 135-70Q157-62 151-38Q141-60 121-41Q106-46 119-57Q95-58 83-33Q77-45 84-50Q66-50 59-22Q54-34 63-39Q51-36 44-20Z"
            fill={metal(id, "shell")}
          />
          <path
            d="M-33 127Q-3 72 34 2Q45-16 45-22Q27 51-33 127M-36 152Q45 63 42 55Q61 53-36 152"
            fill={metal(id, "lagoon")}
          />
          <path d="M-33 101Q44 82 72-34Q32 64-33 101M96-28Q94 21 154 77Q105 41 96-28" fill={metal(id, "gilt")} />
          {range(6).map((i) => (
            <circle key={i} cx={116 + i * 10} cy={-35 + 5 * Math.sin(i * 2)} r={1.8 + (i % 3)} fill="#ffebbc" />
          ))}
        </g>
        <g id={id + "-crane"}>
          <path d="M-23 3L-73 21L-28 13L-71 15L-25-1" fill={metal(id, "gilt")} />
          <g className={s.rearWing}>
            <path d="M-14 4L-43-52L-45-77Q-20-62-6-36L9-1Z" fill={metal(id, "indigo")} />
            <path d="M-6-7L-25-45L-10-37L5-24L11-6Z" fill={metal(id, "shell")} />
          </g>
          <path d="M-37 8Q-18-14 1-3Q22-1 30-17Q39-27 46-21Q42-14 37-14Q22 13-9 15Z" fill={metal(id, "shell")} />
          <path d="M-16 8Q13 15 33-18Q26 6 0 13L-19 12Z" fill="#c4955a" opacity=".6" />
          <g className={s.frontWing}>
            <path d="M-5 5Q-38-7-63-57Q-35-17-9-21Q19-7 6 3Z" fill={metal(id, "shell")} />
            {range(8).map((i) => (
              <path
                key={i}
                d="M8 8Q-28-5-62-42Q-41-30 1-21Q15-11 8 8Z"
                fill={metal(id, i < 3 ? "indigo" : "shell")}
                stroke="#d8b481"
                strokeWidth=".63"
                transform={`rotate(${-i * 4}) scale(${1 - 0.053 * i})`}
              />
            ))}
            <path d="M11 3Q7-10-12-14L-38-28Q-18-23-5-23L11-9Z" fill={metal(id, "gilt")} />
          </g>
          <path d="M29-15Q34-33 45-22L41-17Z" fill="#bc4134" />
          <path d="M43-21L68-20L43-17Z" fill="#f9dc8a" />
          <circle cx="39" cy="-20" r="1.65" fill="#1c2c3e" />
        </g>
        <Glow name={id + "-dawn"} c="#ffad56" />
      </defs>
      {[0, 1].map((k) => (
        <g key={k} transform={k ? "translate(1600 0) scale(-1 1)" : undefined}>
          {[256, 529, 809].map((y, i) => (
            <g key={y} transform={`translate(7 ${y - 102 * k}) scale(${i === 1 ? 0.84 : 0.69})`}>
              <g className={s.tidal} style={timing(-i * 1.82 - k * 2.58)}>
                <use href={"#" + id + "-crest"} />
              </g>
            </g>
          ))}
        </g>
      ))}
      <g stroke="#ffeab4" fill="none" opacity=".47" className={s.sunsweep}>
        {range(4).map((i) => (
          <path key={i} d={`M${507 + 68 * i} ${548 + i * 43}q45 27 106-9t166 3t112-17`} strokeWidth={i % 2 ? 3 : 1} />
        ))}
      </g>
    </>
  );
}
function Herons({ id }: SceneId) {
  return (
    <g className={s.reveal}>
      <ellipse cx="801" cy="498" rx="290" ry="290" fill={`url(#${id}-dawn)`} className={s.moonlight} />
      {[0.8, 0.52, 0.61].map((scale, i) => (
        <g key={i} transform={`translate(${-67 * i} ${(i === 1 ? -1 : 1) * i * 56})`}>
          <g className={s.craneFlight} style={timing(0.194 * i)}>
            <use href={"#" + id + "-crane"} transform={`scale(${scale})`} />
          </g>
        </g>
      ))}
    </g>
  );
}

function Harbor({ id }: SceneId) {
  return (
    <>
      <defs>
        <linearGradient id={id + "-mist"} x1="0" x2=".05" y1=".1" y2="1">
          <stop stopColor="#fff7e4" stopOpacity=".67" />
          <stop offset=".45" stopColor="#b6deee" stopOpacity=".36" />
          <stop offset="1" stopColor="#6a86b1" stopOpacity="0" />
        </linearGradient>
        <g id={id + "-cloud"}>
          <path
            d="M-132 18Q-129-13-82-11Q-73-52-32-37C-7-116 72-92 77-24Q135-33 140 8L131 43L-165 41Z"
            fill={metal(id, "mist")}
          />
          <ellipse cy="6" rx="168" ry="62" fill={metal(id, "mist")} opacity=".86" />
          <path d="M-177 11Q-26-11 142 0Q63 10-177 11M-97 18Q40 13 178 16Q38 19-97 18" fill="#def4ef" opacity=".67" />
        </g>
        <g id={id + "-gull"} fill={metal(id, "shell")}>
          <path d="M-3 3Q-22-7-30-2Q-18-16 0-3Q19-18 29-8Q16-11 3 4Z" className={s.gull} />
        </g>
        <g id={id + "-yacht"}>
          <path d="M-92 4C-53 9 36 9 72 1C39 13-47 14-92 10Z" fill="#ffc179" opacity=".46" />
          <path d="M-130 36Q-71 20-23 38L-24 41Q-51 28-130 36M-130 44Q-72 38-43 40L-64 44Z" fill="#61d6f2" opacity=".63" />
          <ellipse cx="-62" cy="35" rx="52" ry="16" fill={metal(id, "lightPool")} />
          <path d="M-89-32L-48-18L-27-5L-69-3L-53-9Z" fill={metal(id, "gilt")} />
          <path
            d="M-19-68V24M29-43V21M-54-37V16 M-96 5L-19-62L83 5"
            stroke={metal(id, "gilt")}
            strokeWidth="2"
            fill="none"
          />
          <path d="M-20-69C-38-84-42-60-78-77Q-58-57-39-62L-20-64Z" fill={metal(id, "lagoon")} />
          <path
            d="M-19-64L-20-50L-52-48L-57-39L-68-37L-70-8L-44 2L-30 15L-8 13L13-3L18-26L-2-42L-12-49Z"
            fill={metal(id, "indigo")}
          />
          {[
            [-52, -36, 24],
            [-18, -61, 40],
            [26, -39, 30],
          ].map(([x, y, r], i) => (
            <g key={i} transform={`translate(${x} ${y}) scale(${r / 30})`}>
              <path
                d="M-12 5L13 0Q28 19 13 40L-14 44Q-4 21-12 5"
                fill={metal(id, i % 2 ? "lagoon" : "shell")}
                stroke={metal(id, "gilt")}
                strokeWidth="1.27"
              />
              <path d="M-8 7L-2 5Q12 23-3 39L-8 42Q2 22-8 7" fill="#d9ffff" opacity=".38" />
              <path
                d="M2 4Q17 22 2 41M8 3Q23 20 9 39M-10 10L16 5M-11 37L15 32"
                fill="none"
                stroke="#785430"
                strokeWidth=".57"
                opacity=".82"
              />
              <path d="M-14 5L16-1 M-16 45L17 39" stroke="#f1cc8a" strokeWidth="2.1" />
              <use href={"#" + id + "-pendant"} transform="translate(4 21) scale(.205)" />
            </g>
          ))}
          <path
            d="M-75 11Q-15 28 60 5L94-23L73 15Q49 46-12 39L-56 31Z"
            fill={metal(id, "indigo")}
            stroke={metal(id, "gilt")}
            strokeWidth="3"
          />
          <path d="M-72 13Q-2 31 83 1L71 13L29 28L-22 32L-60 22Z" fill={metal(id, "gilt")} />
          <path
            d="M-85-24L-54 0L-22 6L-10 13L-51 10L-31 19Q-68 16-85-24Z"
            fill={metal(id, "shell")}
            stroke={metal(id, "gilt")}
          />
          <path d="M45 19Q53-7 75-10L93-29Q82-1 66 3L69 5L61 11Z" fill={metal(id, "shell")} stroke={metal(id, "gilt")} />
          <path d="M-44 24Q3 34 56 16" fill="none" stroke="#ffe8ad" strokeWidth="3.1" strokeDasharray="4 3" />
          <path d="M-35 37L-12 55L21 48L33 35L7 40Z" fill={metal(id, "gilt")} />
          {[-33, 0, 35].map((x) => (
            <g key={x} transform={`translate(${x} ${x === 0 ? 44 : 35})`}>
              <ellipse rx="14" ry="15" fill={metal(id, "lightPool")} />
              <path d="M-5-4L4-4L0 12Z" fill="#e7fff3" />
            </g>
          ))}
        </g>
      </defs>
      {[0, 1].map((side) => (
        <g key={side} transform={side ? "translate(1600 0) scale(-1 1)" : undefined}>
          {[150, 443, 767].map((y, i) => (
            <g key={i} transform={`translate(18 ${y + 62 * side}) scale(${0.51 + i * 0.32})`} opacity=".58">
              <use
                href={"#" + id + "-cloud"}
                className={s.passingCloud}
                style={timing(-i * 4.71 - side * 6.3, 14 + i * 1.23)}
              />
            </g>
          ))}
          <g transform={"translate(139 " + (side ? 697 : 291) + ")"}>
            <g className={s.coasting} style={timing(-side * 6.1)}>
              {[
                [-40, 24],
                [0, 0],
                [44, 21],
              ].map(([x, y]) => (
                <use key={x} href={"#" + id + "-gull"} x={x} y={y} />
              ))}
            </g>
          </g>
        </g>
      ))}
    </>
  );
}
function Airship({ id }: SceneId) {
  return (
    <g className={s.airPass}>
      <ellipse cx="-54" cy="4" rx="171" ry="44" fill={metal(id, "lightPool")} opacity=".58" />
      <path
        d="M-217 61Q-155 12-49 24T83 11M-151 27Q-80-23 21 2M-98 43Q-28 52 73 17"
        fill="none"
        stroke={metal(id, "shell")}
        strokeWidth="2.2"
        opacity=".72"
      />
      {[-2, -1, 0, 1, 2].map((n) => (
        <g key={n} transform={`translate(${65 - 65 * Math.abs(n)} ${n * 45}) scale(${n === 0 ? 1.81 : 1.23})`}>
          <use href={"#" + id + "-gull"} />
        </g>
      ))}
      <Shimmer x={70} y={-13} delay={-0.61} />
    </g>
  );
}
