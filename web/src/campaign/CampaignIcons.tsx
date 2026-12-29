const drawings = {
  map: <><path d="m2 5 7-3 6 3 7-3v17l-7 3-6-3-7 3Zm7-3v17m6-14v17" /><path d="m4.5 12 2-2m11 3 2-3" /></>,
  deck: <><rect x="8" y="3" width="12" height="16" rx="1.5" /><path d="M5 6H3v15h12m-4-10 3-4 3 4-3 4Z" /></>,
  market: <><path d="M3 10V8l2-5h14l2 5v2a3 3 0 0 1-6 0 3 3 0 0 1-6 0 3 3 0 0 1-6 0ZM5 14v7h14v-7M9 10l1-7m5 7-1-7m-4 18v-5h4v5" /></>,
  rewards: <><path d="M3 10v10h18V10zm0 0V8a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4v2M7 4v16M17 4v16" /><rect x="10" y="9" width="4" height="5" rx="1" /></>,
  scout: <><path d="m3 4 6 5 3-7 3 7 6-5-3 12H6ZM6 20h12" /><path d="m11 12 1-1 1 1-1 1Z" /></>,
  coin: <><circle cx="12" cy="12" r="9" /><path d="m12 6 4 6-4 6-4-6Z" /></>,
  back: <path d="m10 5-7 7 7 7M3 12h18" />,
  arrow: <path d="m14 5 7 7-7 7M21 12H3" />,
  close: <path d="m6 6 12 12M6 18 18 6" />,
  shield: <><path d="M12 2 3 5v5c0 5 4 9 9 12 5-3 9-7 9-12V5Z" /><path d="m8 11 3 3 5-5" /></>,
  swords: <path d="M4 3h3l12 13-3 3L4 6Zm11 16 5-5m-2 4 4 4m-11-8-4 5-3-3 4-4m5-5 4-4h3v3l-4 4M3 14l6 6m-4-2-3 3" />,
  book: <path d="M12 6c-4-2-7-2-10-2v15c4 0 7 0 10 2 3-2 6-2 10-2V4c-3 0-6 0-10 2Zm0 0v15" />,
  compass: <><circle cx="12" cy="12" r="8.5" /><path d="M12 1v4m0 14v4M1 12h4m14 0h4M6.5 17.5l3.2-7.8 7.8-3.2-3.2 7.8Z" /><path d="m9.7 9.7 4.6 4.6" /></>,
  swap: <path d="M3 8h17m-5-5 5 5-5 4m6 4H4m5 5-5-5 5-4" />,
};

export function Icon({ name, size = 20 }: { name: keyof typeof drawings; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round">{drawings[name]}</svg>;
}
