/** "in 3 h 20 min" or "2 h late", from now to a deadline. */
export function timeLeft(due: string, now = Date.now()): { text: string; late: boolean } {
  const min = Math.round((new Date(due).getTime() - now) / 60_000), left = Math.abs(min);
  const span = left >= 48 * 60 ? `${Math.floor(left / 1440)} days` : left >= 60 ? `${Math.floor(left / 60)} h ${left % 60} min` : `${left} min`;
  return { text: min < 0 ? `${span} late` : `${span} left`, late: min < 0 };
}
