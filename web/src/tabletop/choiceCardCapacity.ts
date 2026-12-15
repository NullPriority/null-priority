export const compactChoiceCardHeight = 76;
const largestChoiceCardHeight = 176;

export function choiceArtworkHeight(count: number, width: number, height: number, columnGap: number, rowGap: number) {
  const capacity = (art: number) => Math.floor((width + columnGap) / (art * 63 / 88 + 12 + columnGap))
    * Math.floor((height + rowGap) / (art + 27 + rowGap));
  let smallest = compactChoiceCardHeight;
  let largest = largestChoiceCardHeight;
  while (smallest < largest) {
    const candidate = Math.ceil((smallest + largest) / 2);
    if (capacity(candidate) >= count) smallest = candidate;
    else largest = candidate - 1;
  }
  return smallest;
}
