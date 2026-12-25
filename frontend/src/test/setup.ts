import "@testing-library/jest-dom/vitest";

// Node's experimental localStorage can shadow jsdom's and be undefined
// without --localstorage-file; provide a minimal in-memory stub.
if (typeof globalThis.localStorage === "undefined"
    || globalThis.localStorage === null) {
  const store = new Map<string, string>();
  const stub: Storage = {
    get length() { return store.size; },
    clear: () => store.clear(),
    getItem: (k: string) => store.get(k) ?? null,
    key: (i: number) => [...store.keys()][i] ?? null,
    removeItem: (k: string) => { store.delete(k); },
    setItem: (k: string, v: string) => { store.set(k, String(v)); },
  };
  Object.defineProperty(globalThis, "localStorage", { value: stub });
}

