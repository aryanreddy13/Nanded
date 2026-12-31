/** A random id; `crypto.randomUUID` exists only on https and localhost. */
export const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
