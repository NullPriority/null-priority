export const rad = Math.PI * 2;
export const clamp = (n: number) => Math.min(1, Math.max(0, n));
export const clampRange = (value: number, minimum: number, maximum: number) =>
  Math.max(minimum, Math.min(maximum, value));
export const ease = (n: number) => clamp(n) ** 2 * (3 - 2 * clamp(n));
export const hash = (n: number) => {
  const t = Math.sin(n * 77.39 + 7.1) * 21361.6;
  return t - Math.floor(t);
};
export const noHit = () => undefined;
