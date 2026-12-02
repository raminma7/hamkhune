/** The first dictionary that has `key` wins: the administrators' override in the interface language, the bundled
 *  text, then English (override, then bundled). Kept free of imports so it can be unit-tested on its own. */
export function lookup<V>(key: string, dicts: Record<string, V>[]): V | undefined {
  for (const d of dicts) {
    const v = d[key];
    if (v !== undefined && v !== null && v !== "") return v;
  }
  return undefined;
}
