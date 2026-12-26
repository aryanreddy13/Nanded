/** Lightweight cross-tab carry-over store so Sevak AI can prefill Register text cleanly without submitting. */
type Listener = (text: string) => void;

let pending = "";
const listeners = new Set<Listener>();

export function carryToRegister(text: string): void {
  pending = text.trim();
  for (const fn of listeners) fn(pending);
}

export function consumeCarriedText(): string {
  const value = pending;
  pending = "";
  return value;
}

export function onCarriedText(fn: Listener): () => void {
  listeners.add(fn);
  if (pending) {
    const value = pending;
    pending = "";
    fn(value);
  }
  return () => { listeners.delete(fn); };
}
