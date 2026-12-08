// Catalog responses contain only public card metadata. The endpoints still require a signed-in browser tab.
export function catalogCache<T>(limit: number, lifetime = 5 * 60_000) {
  const cached = new Map<string, { value: T; expires: number }>();
  const pending = new Map<string, Promise<T>>();

  function get(key: string): T | undefined {
    const hit = cached.get(key);
    return hit && hit.expires > Date.now() ? hit.value : undefined;
  }

  function load(key: string, fetchValue: () => Promise<T>): Promise<T> {
    const value = get(key);
    if (value !== undefined) return Promise.resolve(value);
    const existing = pending.get(key);
    if (existing) return existing;
    const request = fetchValue().then((value) => {
      cached.delete(key);
      cached.set(key, { value, expires: Date.now() + lifetime });
      if (cached.size > limit) cached.delete(cached.keys().next().value!);
      return value;
    }).finally(() => pending.delete(key));
    pending.set(key, request);
    return request;
  }

  return { get, load };
}
