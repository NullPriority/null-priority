import { memo, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import type { StoryProps, StoryEvent } from "./storyTypes";
import type { World } from "../worlds";
import s from "./waterStories.module.css";

import { range, timing, Shimmer, Ripple, Spray, metal } from "./waterStoryDetails";
import type { SceneId } from "./waterStoryDetails";

export type Theme = SceneId & { world: World };

// The farewell is projected from the public location of the departing seat.
// Inward flourishes are short. Travelling objects exit across the nearer rail.
export function Departure({ id, world, focal }: Theme & Pick<StoryProps, "focal">) {
  const x = Math.max(83, Math.min(1517, focal?.x ?? 800));
  const y = Math.max(107, Math.min(885, focal?.y ?? 250));
  const side = x < 800 ? -1 : 1;
  const dx = side === 1 ? 1710 - x : x + 110;
  const rise = y < 190 ? 76 : -103;
  const trajectory = {
    "--leap": dx * 0.21 + "px",
    "--wave": dx * 0.55 + "px",
    "--exit": dx + "px",
    "--rise": rise + "px",
  } as CSSProperties;
  return (
    <g transform={`translate(${x} ${y}) scale(${side} 1)`} style={trajectory}>
      <g transform="scale(1.22)">
        {world === "tide" && (
          <>
            <Ripple x={0} y={16} r={131} />
            <g className={s.submerge}>
              <ellipse rx="65" ry="32" fill={metal(id, "blue")} />
            </g>
            <g className={s.followStream}>
              <use href={"#" + id + "-pendant"} transform="scale(.46)" />
              <ellipse rx="71" ry="52" fill={`url(#${id}-moon)`} />
            </g>
          </>
        )}
        {world === "reef" && (
          <>
            <ellipse rx="138" ry="96" fill={`url(#${id}-aqua)`} className={s.submerge} />
            <use href={"#" + id + "-bubbles"} className={s.bubbles} style={timing(0, 1.85)} />
            {[0, 1, 2, 3, 4].map((i) => (
              <g key={i} transform={`translate(${i * 11 - 22} ${(i % 2 === 0 ? 1 : -1) * i * 13})`}>
                <g className={s.followStream} style={timing(i * 0.083)}>
                  <use href={"#" + id + "-tang"} transform={`scale(${i === 0 ? 1.8 : 1.06})`} className={s.tang} />
                </g>
              </g>
            ))}
          </>
        )}
        {world === "jade" && (
          <>
            <Ripple x={14} y={22} r={111} color="#e5ffae" />
            <g className={s.submerge}>
              <Lotus id={id} color="#f5c385" />
            </g>
            <g className={s.followStream}>
              {range(6).map((i) => (
                <g key={i} transform={`rotate(${i * 60}) translate(${i * 8} 0)`}>
                  <path d="M0 0Q13-23 45-6Q24 12 0 0" fill={i % 2 ? "#ccef8d" : "#6adfb8"} />
                  <path d="M2 0L43-6" stroke="#f9efb0" strokeWidth="1.6" />
                </g>
              ))}
            </g>
          </>
        )}
        {world === "glacier" && (
          <>
            <g className={s.frostSnap}>
              <Snowflake id={id} />
            </g>
            {range(9).map((i) => (
              <g key={i} transform={"rotate(" + i * 40 + ")"}>
                <use href={"#" + id + "-ice"} className={s.splinter} style={timing(i * 0.036)} />
              </g>
            ))}
          </>
        )}
        {world === "lido" && (
          <>
            <Spray x={0} y={28} delay={0.31} />
            <Ripple x={0} y={28} r={139} delay={0.26} />
            <g className={s.submerge}>
              <use href={"#" + id + "-vase"} transform="scale(.73)" />
            </g>
            <g className={s.followStream}>
              <ellipse rx="94" ry="52" fill={metal(id, "lightPool")} />
              <use href={"#" + id + "-pendant"} transform="scale(.51)" />
            </g>
          </>
        )}
        {world === "paper" && (
          <>
            <g className={s.inkSun}>
              <circle r="49" fill="#d55236" />
              <circle r="54" fill="none" stroke="#fdce8c" strokeWidth="2" />
            </g>
            <g className={s.followStream}>
              <use href={"#" + id + "-crane"} />
              {range(5).map((i) => (
                <path
                  key={i}
                  d="M0 0L-20-16L-13 9Z"
                  fill="#fff5d6"
                  transform={`translate(${-53 - i * 18} ${18 * Math.sin(i * 3)}) rotate(${i * 35})`}
                />
              ))}
            </g>
          </>
        )}
        {world === "voyage" && (
          <>
            <path d="M0-10C23 2-35 47 6 89" fill="none" stroke="#f5aa4d" strokeWidth="4" className={s.submerge} />
            <g className={s.castOff}>
              <use href={"#" + id + "-yacht"} />
            </g>
            <g className={s.submerge}>
              <use href={"#" + id + "-cloud"} transform="translate(-17 21) scale(.79)" />
            </g>
          </>
        )}
      </g>
    </g>
  );
}
function Lotus({ color, id }: { color: string; id: string }) {
  return (
    <g>
      <ellipse rx="73" ry="74" fill={metal(id, "halo")} />
      {range(12).map((i) => (
        <g key={i} transform={"rotate(" + i * 30 + ")"}>
          <path d="M-5 3Q-24-21 0-65Q26-25 0 5Z" fill={metal(id, i % 3 ? "shell" : "gilt")} />
          <path d="M0 4Q16-30 0-61L-5-29Z" fill={color} opacity=".42" />
          <path d="M0-50Q-13-35-4-17M1-55Q7-35 5-29" stroke="#fff5b9" strokeWidth=".9" opacity=".66" fill="none" />
        </g>
      ))}
      {range(8).map((i) => (
        <g key={i} transform={"rotate(" + i * 45 + ")"}>
          <path d="M0 6Q-20-11 0-41Q22-12 0 6Z" fill={metal(id, "gilt")} />
          <path d="M0 2Q-11-14 0-39L4-23Z" fill={color} />
        </g>
      ))}
      <circle r="15" fill={metal(id, "gilt")} />
      <circle r="10" fill={metal(id, "stone")} />
      <circle r="3" cy="-5" cx="-4" fill="#fffddd" />
    </g>
  );
}
function Snowflake({ id }: SceneId) {
  return (
    <g>
      <circle r="103" fill="none" stroke={metal(id, "gilt")} strokeWidth="1.38" />
      <circle r="80" fill="none" stroke="#deffff" opacity=".5" strokeWidth="1.15" strokeDasharray="6 2" />
      {range(6).map((i) => (
        <g key={i} transform={"rotate(" + i * 60 + ")"}>
          <path d="M0-149L15-87L8-36L0 5L-13-55L-9-89Z" fill={metal(id, "shell")} />
          <path d="M0-149L2-26L-7-12L-11-73Z" fill={metal(id, "lagoon")} />
          <path d="M0-102L9-78L0-61L-8-78Z" fill={metal(id, "stone")} stroke={metal(id, "gilt")} strokeWidth="1.9" />
          {[-1, 1].map((s) => (
            <g key={s} transform={"scale(" + s + " 1)"}>
              <path d="M0-52L23-87L42-98L17-52L6-48Z" fill={metal(id, "shell")} />
              <path d="M2-22L24-51L34-60L20-24L3 0Z" fill={metal(id, "lagoon")} />
              <path d="M2-53L39-95M4-22L31-56" fill="none" stroke="#e0fff8" strokeWidth="1.37" />
              <path d="M2-29C19-43 17-14 37-53Q19-8 0-13" fill="none" stroke={metal(id, "gilt")} strokeWidth="2.27" />
            </g>
          ))}
        </g>
      ))}
      <circle r="24" fill={metal(id, "gilt")} />
      <circle r="19" fill={metal(id, "stone")} />
    </g>
  );
}

// The winner title occupies x=580…1020 and y=390…610. Major silhouettes
// crown that space. The brighter parts of each parade remain beyond it.
export function Triumph({ world, id }: Theme) {
  const mirror = "translate(1600 0) scale(-1 1)";
  if (world === "tide")
    return (
      <>
        <defs>
          <radialGradient id={id + "-pearl"} cx=".37" cy=".22" r=".81">
            <stop stopColor="#fffdea" />
            <stop offset=".64" stopColor="#a9faff" />
            <stop offset=".92" stopColor="#94afdc" />
            <stop offset="1" stopColor="#286491" />
          </radialGradient>
          <g id={id + "-lily"}>
            <Lotus id={id} color="#efafda" />
          </g>
        </defs>
        <g transform="translate(800 209)">
          <g className={s.moonrise}>
            <ellipse rx="402" ry="304" fill={`url(#${id}-blue)`} />
            <circle r="133" fill={metal(id, "gilt")} />
            <circle r="126" fill={metal(id, "pearl")} />
            <path d="M-80 96Q34 123 93 31Q121-9 73-94Q171-7 88 86Q13 155-80 96" fill={metal(id, "indigo")} opacity=".54" />
            <path d="M-119-23Q-85-68-43-76C-49-51 -24-47-32-21Q-75-25-53 9Q-93 47-118 28Z" fill="#90d6d5" opacity=".33" />
            <path d="M41-84L57-42L13-13L11-35L-2-38L19-61Z" fill="#5ce4d5" opacity=".25" />
            {[29, 63, 96, 119].map((a, j) => (
              <circle key={a} r={j + 4} cx={a * 0.76 - 99} cy={a * 0.31 - 18} fill={metal(id, "shell")} opacity=".35" />
            ))}
            <path d="M-104 11A114 114 0 0 1 27-112" stroke="#fffbdc" strokeWidth="4" fill="none" opacity=".52" />
            <path
              d="M-116-55Q-35-111 61-74M-111-67Q-50-129 43-105M-117 23Q0 115 118 9"
              fill="none"
              stroke="#fff9c5"
              strokeWidth="2.3"
              opacity=".8"
            />
            <g className={s.moonClock}>
              <circle
                r="160"
                fill="none"
                stroke={metal(id, "gilt")}
                strokeWidth="11"
                strokeDasharray="1 7"
                pathLength="480"
              />
              <circle r="172" fill="none" stroke="#ffeac2" strokeWidth="2.3" pathLength="80" strokeDasharray="18 2" />
              {[0, 90, 180, 270].map((a) => (
                <path
                  key={a}
                  transform={"rotate(" + a + ")"}
                  d="M0-195L8-172L0-154L-8-172Z"
                  fill={metal(id, "shell")}
                  stroke="#ffc25e"
                />
              ))}
            </g>
          </g>
        </g>
        {[0, 1].map((i) => (
          <g key={i} transform={i ? mirror : undefined}>
            <g className={s.reveal}>
              {range(3).map((k) => (
                <g key={k} transform={`translate(${89 + k * 171} ${649 + k * 38})`}>
                  <g className={s.lantern} style={timing(k * 0.32 + i * 0.18)}>
                    <ellipse rx="123" ry="114" fill={`url(#${id}-moon)`} />
                    <use href={"#" + id + "-lily"} transform="scale(.61)" />
                    <path d="M0 50Q-10 64 4 91Q8 100 6 132Q10 103 16 76Q12 62 0 50Z" fill="#ffe995" opacity=".42" />
                  </g>
                </g>
              ))}
            </g>
          </g>
        ))}
        {range(7).map((i) => (
          <g key={i} transform={`translate(${800 + (i - 3) * 153} ${734 + Math.abs(i - 3) * 29})`}>
            <Ripple x={0} y={0} delay={0.67 + Math.abs(i - 3) * 0.23} r={74} />
            <g className={s.burst} style={timing(0.68 + Math.abs(i - 3) * 0.23)}>
              <use href={"#" + id + "-lily"} transform={"scale(" + (i === 3 ? 1.5 : 1) + ")"} />
            </g>
          </g>
        ))}
      </>
    );
  if (world === "reef")
    return (
      <>
        <defs>
          <linearGradient id={id + "-crown"} x1="0" x2=".08" y1="0" y2="1">
            <stop stopColor="#fffbe1" />
            <stop offset=".3" stopColor="#fdd278" />
            <stop offset=".62" stopColor="#c87035" />
            <stop offset=".76" stopColor="#ffe6a2" />
            <stop offset="1" stopColor="#bb7442" />
          </linearGradient>
          <linearGradient id={id + "-coral"} x1=".2" x2=".7" y1="0" y2="1">
            <stop stopColor="#ffdf9f" />
            <stop offset=".32" stopColor="#ff9b76" />
            <stop offset="1" stopColor="#d54875" />
          </linearGradient>
          <g id={id + "-frond"} fill="none" strokeLinecap="round">
            <path
              d="M-21 21Q14-47-10-114C-16-147-2-182 12-205Q5-163 17-151Q5-156 3-165Q-5-138 4-119C28-73 24-8 14 19Z"
              fill={metal(id, "coral")}
            />
            <path
              d="M-3-92C-78-95-44-122-89-165Q-68-150-67-157C-35-145-72-105 1-109Z M9-32Q46-52 44-120C34-163 66-162 72-188C72-158 49-174 55-110C61-76 45-26 4-13Z M-3-41Q-73-36-87-97Q-62-52-1-56Z"
              fill={metal(id, "coral")}
            />
            <path d="M0-6L-34-62L-35-96L-26-83L-21-111L-11-52L7-44Z" fill={metal(id, "gilt")} opacity=".55" />
            <path
              d="M2-6Q17-62-1-113M-8-98Q-42-101-50-119M19-36Q43-61 47-92"
              stroke="#ffdf9a"
              strokeWidth="1.95"
              opacity=".69"
            />
            <path
              d="M-21-105Q-54-137-33-162M-44-71Q-96-65-117-126M-53-109Q-81-100-107-136M-29-104Q-34-138-23-143M52-74Q101-97 82-151M59-88L92-116L99-151M50-120Q80-134 77-159M50-134Q21-131 26-165 M44-65Q11-78 21-118"
              stroke={metal(id, "coral")}
              strokeWidth="5.3"
            />
            <path
              d="M-18 28C-36-7-107-47-108-84Q-57-51-47-29L-58-96Q-22-73-3 14M4 9Q43-38 91-43Q60-6 21-1L17-1Q27-32 42-42L41-46Z"
              fill={metal(id, "lagoon")}
            />
            <path d="M4 1Q57-7 91-43M-5 9Q-20-52-55-92M-22 19Q-56-31-100-75" stroke="#ccbb77" strokeWidth="2" />
            {[
              [12, -205],
              [-87, -94],
              [-89, -165],
              [-33, -162],
              [100, -151],
              [29, -165],
              [21, -118],
              [75, -159],
              [-111, -133],
            ].map(([x, y]) => (
              <circle key={x} cx={x} cy={y} r="3.8" fill={metal(id, "shell")} />
            ))}
          </g>
        </defs>
        {[0, 1].map((side) => (
          <g key={side} transform={side ? mirror : undefined}>
            <ellipse cx="184" cy="518" rx="322" ry="412" fill={`url(#${id}-aqua)`} opacity=".65" />
            {range(4).map((i) => (
              <g
                key={i}
                transform={`translate(${-10 + 134 * i} ${940 + 28 * i}) rotate(${-9 + i * 8}) scale(${1.78 - 0.23 * i})`}
              >
                <g className={s.coralRise} style={timing(i * 0.137)}>
                  <use href={"#" + id + "-frond"} />
                </g>
              </g>
            ))}
            <g transform="translate(790 222)">
              <g className={s.garland}>
                {range(14).map((i) => {
                  const a = (i - 7) * 0.37;
                  return (
                    <use
                      href={"#" + id + "-tang"}
                      key={i}
                      transform={`translate(${-343 + 253 * Math.cos(a)} ${129 * Math.sin(a)}) rotate(${a * 57.296 + 90}) scale(${0.88 + i * 0.034})`}
                    />
                  );
                })}
              </g>
            </g>
          </g>
        ))}
        <g transform="translate(800 214)">
          <g className={s.burst}>
            <ellipse rx="256" ry="155" fill={metal(id, "halo")} />
            {[-1, 1].map((k) => (
              <g key={k} transform={"scale(" + k + " 1)"}>
                {range(7).map((i) => (
                  <path
                    key={i}
                    d="M98 60Q197 63 261-114Q147-8 105-31Z"
                    fill={metal(id, i % 2 ? "indigo" : "shell")}
                    stroke={metal(id, "gilt")}
                    strokeWidth="3"
                    transform={`rotate(${i * 6 - 16}) scale(${1 - i * 0.035})`}
                  />
                ))}
                <path
                  d="M90-42Q128 43 185 14Q264-11 210-41Q171-53 185-16"
                  fill="none"
                  stroke={metal(id, "gilt")}
                  strokeWidth="6"
                />
              </g>
            ))}
            <path
              d="M-101 86L-148-62L-61 2L0-113L61 2L148-62L101 86Z"
              fill={`url(#${id}-crown)`}
              stroke="#fffde9"
              strokeWidth="4"
            />
            <path d="M-99 59L-127-28L-60 30L0-84L60 30L127-28L99 59Z" fill={metal(id, "indigo")} />
            <path
              d="M-129-28L-62 28L-97 58M-60 30L0-84L-40 46M57 30L127-28L97 58M60 33L0-84L42 60"
              fill={metal(id, "gilt")}
            />
            <path
              d="M-108 58Q0 89 108 58L101 91Q0 118-101 91Z"
              fill={`url(#${id}-crown)`}
              stroke="#fff1ca"
              strokeWidth="4"
            />
            {[
              [-149, -66],
              [0, -117],
              [149, -66],
            ].map(([x, y]) => (
              <circle key={x} cx={x} cy={y} r="17" fill={metal(id, "stone")} stroke={metal(id, "gilt")} strokeWidth="5" />
            ))}
            <path
              d="M-109 45Q-51 25-68-2Q-32 8-40-14L0-84L40-14Q32 8 68-2Q51 25 109 45C88 93-77 93-109 45Z"
              fill={metal(id, "indigo")}
              stroke={metal(id, "gilt")}
              strokeWidth="5.5"
            />
            {[-1, 1].map((k) => (
              <g key={k} transform={"scale(" + k + " 1)"}>
                <path
                  d="M23 50Q59 32 49 8Q92 24 68 56L87 42Q108 18 107 35Q93 78 47 57Q72 32 63 27Z"
                  fill={metal(id, "gilt")}
                />
                <use href={"#" + id + "-pendant"} transform="translate(106 -3) scale(.49) rotate(36)" />
              </g>
            ))}
            <circle r="33" fill={metal(id, "stone")} cy="13" stroke="#ffcc76" strokeWidth="6" />
            <path d="M0-19L26 7L0 45L-26 7Z" fill="#187f99" />
            <path d="M0-19L26 7L-26 7Z" fill="#5bede5" />
            <path d="M0-19L0 45L-26 7Z" fill="#fbffff8e" />
            {range(9).map((i) => (
              <circle key={i} cx={(i - 4) * 21} cy={88 - 12 * ((i - 4) / 4) ** 2} r="5" fill="#fafffa" />
            ))}
          </g>
        </g>
      </>
    );
  if (world === "jade")
    return (
      <>
        {[0, 1].map((side) => (
          <g key={side} transform={side ? mirror : undefined}>
            {range(4).map((i) => (
              <g key={i} transform={`translate(${i * 105} ${845 + 52 * i}) rotate(${i * 3 + 5})`}>
                <g className={s.coralRise} style={timing((3 - i) * 0.18)}>
                  <use href={"#" + id + "-cane"} transform={"scale(" + (2.05 - i * 0.225) + ")"} />
                </g>
              </g>
            ))}
            <g strokeLinecap="round">
              {range(5).map((i) => (
                <path
                  key={i}
                  d={`M${79 + 42 * i} 1005 Q${74 + i * 63} ${-47 - i * 13} 803 201`}
                  stroke={i % 2 ? "#55dbb1" : "#e5ffd2"}
                  strokeWidth={i % 2 ? 15 : 4}
                  opacity=".62"
                  fill="none"
                  className={s.jet}
                  pathLength="100"
                  style={timing(i * 0.24)}
                />
              ))}
            </g>
            {range(3).map((i) => (
              <Shimmer key={i} x={296 + i * 127} y={357 - i * 63} delay={-0.11 * i} />
            ))}
          </g>
        ))}
        <g transform="translate(800 210)">
          <ellipse rx="407" ry="231" fill={`url(#${id}-jade)`} />
          <g className={s.burst} style={timing(0.58)}>
            <g className={s.moonClock}>
              <g transform="scale(2.8)">
                <Lotus id={id} color="#fbad85" />
              </g>
            </g>
          </g>
        </g>
        <Ripple x={801} y={757} r={217} delay={1.17} color="#ffe4a8" />
        <Ripple x={801} y={757} r={195} delay={2.48} color="#80fada" />
      </>
    );
  if (world === "glacier")
    return (
      <>
        {range(13).map((i) => (
          <g
            key={i}
            transform={`translate(${45 + i * 127} 1008) rotate(${(i - 6) * 4}) scale(${1.45 + Math.abs(i - 6) * 0.54})`}
          >
            <g className={s.coralRise} style={timing(Math.abs(i - 6) * 0.094)}>
              <use href={"#" + id + "-ice"} transform="rotate(13) scale(.63)" />
              <use href={"#" + id + "-ice"} />
              <use href={"#" + id + "-ice"} transform="rotate(-17) scale(.71)" />
            </g>
          </g>
        ))}
        <g transform="translate(800 205)">
          <ellipse rx="650" ry="329" fill={`url(#${id}-polar)`} />
          <g className={s.burst}>
            <g className={s.moonClock}>
              <Snowflake id={id} />
            </g>
          </g>
          {[-1, 1].map((side) => (
            <g key={side} transform={"scale(" + side + " 1)"}>
              {[297, 491, 660].map((x, i) => (
                <g key={x} transform={`translate(${x} ${46 * Math.cos(i * 3)}) scale(${0.78 - 0.165 * i})`}>
                  <g className={s.burst} style={timing(i * 0.22 + 0.37)}>
                    <g className={s.moonClock}>
                      <Snowflake id={id} />
                    </g>
                  </g>
                </g>
              ))}
            </g>
          ))}
        </g>
        <g transform="translate(0 539)">
          <g className={s.polarLights}>
            <use href={"#" + id + "-veil"} fill={`url(#${id}-aurora)`} opacity=".35" />
          </g>
        </g>
      </>
    );
  if (world === "lido")
    return (
      <>
        {[0, 1].map((side) => (
          <g key={side} transform={side ? mirror : undefined}>
            <g transform="translate(219 686) scale(1.5)">
              <g className={s.coralRise}>
                <path d="M-46 0L-70 221H70L46 0Z" fill={metal(id, "shell")} />
                {range(5).map((i) => (
                  <path
                    key={i}
                    transform={`translate(${i * 20 - 40} 0)`}
                    d="M-7 0L-8 195L5 195L5-6Z"
                    fill={metal(id, "indigo")}
                    opacity=".43"
                  />
                ))}
                <path d="M-62 47H62V66H-62ZM-71 142H71V163H-71ZM-79 204H79V218H-79Z" fill={metal(id, "gilt")} />
                <use href={"#" + id + "-pendant"} transform="translate(0 112) scale(.64)" />
                <use href={"#" + id + "-vase"} />
              </g>
            </g>
            {range(6).map((i) => (
              <path
                key={i}
                className={s.jet}
                style={timing(i * 0.095 + 0.52)}
                pathLength="100"
                d={`M219 604 Q${195 + i * 24} ${49 - i * 31} ${719 + i * 16} 247`}
                fill="none"
                stroke={i % 2 ? "#fff5b6" : "#5effe2"}
                strokeWidth={i === 1 ? 17 : 5}
              />
            ))}
            {range(4).map((i) => (
              <path
                key={i}
                className={s.jet}
                style={timing(i * 0.145 + 1.2)}
                pathLength="100"
                d={`M219 604 Q${431 + i * 26} ${500 + i * 24} ${720 - i * 46} 837`}
                fill="none"
                stroke={i % 2 ? "#f0f7e4" : "#5effe2"}
                strokeWidth={i === 2 ? 14 : 4}
              />
            ))}
            <Spray x={620} y={804} delay={2.27 + side * 0.34} />
            <Ripple x={632} y={804} r={175} delay={2.29 + side * 0.34} />
          </g>
        ))}
        <g transform="translate(800 200)">
          <g className={s.burst} style={timing(0.49)}>
            <ellipse rx="263" ry="167" fill={metal(id, "lightPool")} />
            <path d="M-191 8C-136 -52-52-57 0-120Q51-52 191 8Q81-15 0 109Q-81-15-191 8Z" fill={metal(id, "gilt")} />
            <path d="M-143 0Q-36-42 0-93Q36-42 143 0Q42 10 0 91Q-42 10-143 0Z" fill={metal(id, "lagoon")} />
            {[-1, 1].map((k) => (
              <g key={k} transform={"scale(" + k + " 1)"}>
                {range(9).map((i) => (
                  <path
                    key={i}
                    transform={`rotate(${-4 * i + 23}) scale(${1 - i * 0.047})`}
                    d="M34 7Q101-12 195-87Q141 6 34 7"
                    fill={metal(id, "shell")}
                    stroke={metal(id, "gilt")}
                    strokeWidth="4"
                  />
                ))}
              </g>
            ))}
            <use href={"#" + id + "-pendant"} transform="scale(2.11)" />
            <Shimmer x={-12} y={-23} delay={-1.7} scale={2.2} />
          </g>
        </g>
      </>
    );
  if (world === "paper")
    return (
      <>
        <defs>
          <radialGradient id={id + "-sun"} cx=".35" cy=".28" r=".7">
            <stop stopColor="#ffdc88" />
            <stop offset=".31" stopColor="#ff9e5b" />
            <stop offset=".75" stopColor="#c75539" />
            <stop offset="1" stopColor="#812a27" />
          </radialGradient>
        </defs>
        <g transform="translate(800 203)">
          <g className={s.dawn}>
            <ellipse rx="469" ry="303" fill={`url(#${id}-dawn)`} />
            <circle r="136" fill={metal(id, "sun")} stroke={metal(id, "gilt")} strokeWidth="4" />
            <g className={s.moonClock}>
              {range(25).map((i) => (
                <path key={i} d="M-8-142L0-190L8-142Z" transform={`rotate(${14.4 * i})`} fill={metal(id, "gilt")} />
              ))}
            </g>
            <path d="M-282 0H67M-160 20H-32 M26 82H347M156 95H262" stroke="#ffebbf" strokeWidth="6" opacity=".8" />
          </g>
        </g>
        {[0, 1].map((i) => (
          <g key={i} transform={i ? mirror : undefined}>
            <g className={s.surge}>
              <use href={"#" + id + "-crest"} transform="translate(61 657) scale(3.2)" />
              <use href={"#" + id + "-crest"} transform="translate(436 836) scale(1.8)" />
            </g>
            <g transform="translate(129 265)">
              <g className={s.salute}>
                <use href={"#" + id + "-crane"} transform="scale(1.53)" />
                <use href={"#" + id + "-crane"} transform="translate(-134 -47) rotate(4) scale(.82)" />
              </g>
            </g>
          </g>
        ))}
      </>
    );
  return (
    <>
      {[0, 1].map((i) => (
        <g key={i} transform={i ? mirror : undefined}>
          <g className={s.cloudBreak}>
            <use href={"#" + id + "-cloud"} transform="translate(517 315) scale(2.19)" />
            <use href={"#" + id + "-cloud"} transform="translate(104 696) scale(2.46)" />
            <use href={"#" + id + "-cloud"} transform="translate(433 811) scale(2.2)" />
          </g>
          {range(3).map((k) => (
            <g key={k} transform={`translate(${236 + k * 114} ${688 - k * 237}) rotate(-17) scale(${1.08 + k * 0.29})`}>
              <g className={s.fleet} style={timing(0.11 + k * 0.26)}>
                <use href={"#" + id + "-yacht"} />
              </g>
            </g>
          ))}
        </g>
      ))}
      <g transform="translate(800 218)">
        <g className={s.burst} style={timing(0.74)}>
          <use href={"#" + id + "-yacht"} transform="scale(2.19)" />
          <Shimmer x={157} y={-61} scale={2.3} delay={-0.4} />
        </g>
      </g>
    </>
  );
}
