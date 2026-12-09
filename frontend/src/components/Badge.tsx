export function RecBadge({ text = "recommendation" }: { text?: string }) {
  return <span className="ml-1 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium uppercase text-amber-800">{text}</span>;
}
