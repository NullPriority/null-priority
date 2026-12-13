import type {Preset} from "../motion/figureCatalog";

const paths={
 hello:"M7 12 4 7q-1-3 1.5-2L9 10 7 4q0-3 2.4-1l2.1 6-.4-6q1-2 2.6 0l.9 6 1-4q1-2 2.3.3l-.6 7 2-2q2-1 2 1l-3.6 7c-4 6-10 3-12-1L3 12q-.4-2 1.3-1L8 14",
 nice_play:"M9 19H6.5A1.5 1.5 0 0 1 5 17.5V11A1.5 1.5 0 0 1 6.5 9H9m0 10V9l4-7c4 1 .7 6 1.6 6H20q2 0 1.5 2l-2 8q-.5 2-2.5 2h-5z",
 thanks:"M12 20 4 12C-2 5 7 0 12 7 17 0 26 5 20 12L12 20Z",
 good_game:"M2 8l5-4 5 2 5-2 5 4-2 8-5 4-3-1-3 1-6-5z M12 6l-4 4 2 2 4-3 6 6M5 16l3-3 2 2-3 3M10 15l2 2-2 2M14 14l4 4",
 think:"M5 18l1-4a7 7 0 0 1-2-5c0-4 4-7 9-7s9 3 9 7-4 7-9 7H9zM8 9h.1M13 9h.1M18 9h.1M3 21h.5",
 taunt:"M3 5q8 5 18 0v6c0 5-4 9-9 11-5-2-9-6-9-11z M6 10l3 1m9-1-3 1M8 14q5 4 9-1",
 laugh:"M22 12A10 10 0 1 1 2 12a10 10 0 0 1 20 0M6 10l2-2 2 2m4 0 2-2 2 2M7 13q5 2 10 0c-1 7-9 7-10 0Z",
 surprise:"M12 2l2.4 4.8 5.4-2.1-1 5.2 4.2 3-5.5 1.7.1 5.4-5.6-2.7L6.4 20l.2-5.4L1 13l4.3-3.2-1-5.1 5.3 2.1Z M12 9v3m0 2.5v.1",
 celebrate:"M8 20h8m-4-7v7M7 4h10v3q0 6-5 6T7 7ZM7 6H3q0 5 5 5m9-5h4q0 5-5 5",
 challenge:"M12 2l8 3v6q0 7-8 11-8-4-8-11V5zM8 13l4-5 4 5",
 hit:"M13 2 4 14h7l-1 8 10-13h-7z",
 reset:"M3 10a9 9 0 1 1 2 9M3 4v6h6",
 left:"M15 5l-7 7 7 7", right:"M9 5l7 7-7 7",
 close:"M5 5l14 14M5 19 19 5",
 orbit:"M3 10c-4 6 21 6 18 0M7 18C1 2 23 2 17 18m-3-3 3 3 3-3",
} as const;

export function Glyph({name}:{name:Preset|"hit"|"reset"|"left"|"right"|"close"|"orbit"}){
  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65"
    strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]}/></svg>;
}
