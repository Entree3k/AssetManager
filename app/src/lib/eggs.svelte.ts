// Search-box easter eggs: type the exact phrase to set one off.

export type Egg = "infinity" | "hello" | "spoon" | "rosebud" | "bekind" | "rewind" | "home" | "wilson";

const PHRASES: Record<string, Egg> = {
  "to infinity and beyond": "infinity",
  "hello there": "hello",
  "there is no spoon": "spoon",
  "rosebud": "rosebud",
  "bekind": "bekind",
  "be kind": "bekind",
  "rewind": "rewind",
  "theres no place like home": "home",
  "there is no place like home": "home",
  "wilson": "wilson",
};

/** Case, punctuation and extra spaces don't matter: "There's no place like home!" counts. */
export function matchEgg(query: string): Egg | null {
  const q = query.toLowerCase().replace(/[^a-z0-9 ]+/g, "").replace(/\s+/g, " ").trim();
  return PHRASES[q] ?? null;
}

const VHS_KEY = "am.vhs";

function readVhs(): boolean {
  try {
    return localStorage.getItem(VHS_KEY) === "1";
  } catch {
    return false;
  }
}

/** App-wide egg effects, drawn by EasterEggs.svelte. */
class Eggs {
  /** VHS look; stays on (per computer) until "rewind". */
  vhs = $state(readVhs());
  /** A one-off banner while VHS turns on or off. */
  tape = $state<"play" | "rewind" | null>(null);
  sled = $state(0);
  kansas = $state(0);

  setVhs(on: boolean) {
    this.vhs = on;
    this.tape = on ? "play" : "rewind";
    setTimeout(() => (this.tape = null), 1800);
    try {
      localStorage.setItem(VHS_KEY, on ? "1" : "0");
    } catch {
      // Private window or blocked storage: the look just won't be remembered.
    }
  }
}

export const eggs = new Eggs();
