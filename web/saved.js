// Finished recaps the visitor chose to keep. The only thing Fin-ale ever stores.
const KEY = "fin-ale.recaps";

export function savedRecaps() {
  try {
    const all = JSON.parse(localStorage.getItem(KEY)) ?? [];
    return all.filter((s) => s?.recap?.schema_version === 1);
  } catch { return []; }
}
const same = (a, b) => a.recap.year === b.recap.year && a.recap.person.id === b.recap.person.id;
const store = (all) => localStorage.setItem(KEY, JSON.stringify(all));

// Returns false if the browser refuses, as some do in private windows.
export function keep(recap) {
  const entry = { made: new Date().toISOString(), recap };
  try { store([entry, ...savedRecaps().filter((s) => !same(s, entry))]); return true; } catch { return false; }
}
export function remove(entry) { store(savedRecaps().filter((s) => !same(s, entry))); }
export function removeAll() { try { localStorage.removeItem(KEY); } catch { /* nothing stored */ } }
