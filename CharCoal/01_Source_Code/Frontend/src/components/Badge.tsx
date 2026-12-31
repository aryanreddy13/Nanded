/** Marks a value as an AI recommendation, never a decision. */
export function RecBadge({ text = "recommendation" }: { text?: string }) {
  return <span className="ml-1.5 inline-block rounded bg-marigold-tint px-1.5 text-xs font-medium text-[#5c4300]">{text}</span>;
}
