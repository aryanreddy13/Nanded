const PATHS = {
  mic: "M12 3.5a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0v-5a3 3 0 0 0-3-3ZM5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3",
  stop: "M7 7h10v10H7z",
  camera: "M4 8h3.5L9 5.5h6L16.5 8H20v11H4zM12 16.5a3.25 3.25 0 1 0 0-6.5 3.25 3.25 0 0 0 0 6.5Z",
  image: "M4 5h16v14H4zM4 16.500l4.500-4.500 4 4 2.500-2.500 5 5M15.500 9.200v.1",
  sound: "M4 9.5v5h3.5L12 18.5v-13L7.5 9.5zM15.5 9a4.2 4.2 0 0 1 0 6M18 6.5a7.8 7.8 0 0 1 0 11",
  mute: "M4 9.5v5h3.5L12 18.5v-13L7.5 9.5zM16 9.5l5 5M21 9.5l-5 5",
  play: "M8 5.5v13l10.5-6.5z",
  pause: "M8 6v12M16 6v12",
  close: "M6 6l12 12M18 6 6 18",
  search: "M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13ZM15.5 15.5 20.5 20.5",
  shield: "M12 3.5 5 6v5.5c0 4.3 2.9 7.500 7 9 4.100-1.500 7-4.700 7-9V6zM9 12l2.200 2.200L15.300 10",
  phone: "M5 4.500h4l1.700 4.300-2.200 1.600a11.500 11.500 0 0 0 5.100 5.100l1.600-2.200 4.300 1.700v4c0 .6-.5 1-1 1C11 19.500 4.500 13 4 5.500c0-.5.400-1 1-1Z",
  pen: "M4 20l1-4.500L16 4.500 19.500 8 8.500 19zM13.500 7l3.500 3.500",
  chat: "M4 6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H9l-5 4V6Z",
  plus: "M12 5v14M5 12h14",
  copy: "M9 9h10.500v10.500H9zM15 9V4.500H4.500V15H9",
  alert: "M12 4 2.800 19.500h18.400zM12 10v4.500M12 17v.2",
  pin: "M12 21s6.500-6 6.500-11a6.500 6.500 0 0 0-13 0c0 5 6.500 11 6.500 11ZM12 12.300a2.300 2.300 0 1 0 0-4.600 2.300 2.300 0 0 0 0 4.600Z",
  bell: "M6 17V10.500a6 6 0 0 1 12 0V17l1.500 2h-15zM10 21h4",
  people: "M9 11.500a3.250 3.250 0 1 0 0-6.500 3.250 3.250 0 0 0 0 6.500ZM3 19.500c0-3.300 2.700-5.500 6-5.500s6 2.200 6 5.500M16 5.300a3.250 3.250 0 0 1 0 6M17.500 14.300c2.100.7 3.500 2.600 3.500 5.200",
  check: "M5 12.500l4.500 4.500L19 7.500",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 22 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0">
      <path d={PATHS[name]} />
    </svg>
  );
}
