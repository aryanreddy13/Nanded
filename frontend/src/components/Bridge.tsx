const ARCH = "M0 0H220V190H0ZM16 190V112a94 94 0 0 1 188 0V190Z";

/** Stone bridge drawn as a repeating span, so it fits any width without stretching. */
export function Bridge() {
  return (
    <svg aria-hidden="true" className="block h-[150px] w-full md:h-[232px]">
      <defs>
        <pattern id="span" width="220" height="190" patternUnits="userSpaceOnUse" x="50%" y="42">
          <path d={ARCH} fill="#0a5c43" fillRule="evenodd" />
          <path d="M16 190V112a94 94 0 0 1 188 0V190" fill="none" stroke="#063b2c" strokeWidth="9" />
        </pattern>
        <pattern id="rail" width="27.500" height="26" patternUnits="userSpaceOnUse" x="50%">
          <path d="M0 0h27.500v7H0zM10 7h8v19h-8z" fill="#063b2c" />
        </pattern>
      </defs>
      <rect y="120" width="100%" height="120" fill="#eeae08" />
      <rect y="42" width="100%" height="190" fill="url(#span)" />
      <rect y="0" width="100%" height="26" fill="url(#rail)" />
      <rect y="26" width="100%" height="18" fill="#063b2c" />
    </svg>
  );
}

/** The green car that carries the complaint along the road. */
export function Car({ className }: { className: string }) {
  return (
    <div aria-hidden="true" className={className}>
      <svg className="car" viewBox="0 0 200 66" width="188" height="62" fill="none">
        <ellipse cx="100" cy="63" rx="92" ry="2.500" fill="#10231c" opacity="0.25" />
        <path d="M24 40H176V54H24Z" fill="#10231c" />
        <path d="M8 44C6 37 8 31 15 28C38 23 54 8 90 7C110 6.500 121 13 135 24C158 24 178 27 188 35C193 39 194 45 192 50L189 53H175A17.500 17.500 0 0 0 140 53H60A17.500 17.500 0 0 0 25 53H12C9 52 8 48 8 44Z" fill="#0e7a58" />
        <path d="M8 44C40 40 150 39 193 43C193.500 46 193 48.500 192 50L189 53H175A17.500 17.500 0 0 0 140 53H60A17.500 17.500 0 0 0 25 53H12C9 52 8 48 8 44Z" fill="#0a5c43" />
        <path d="M15 28C38 23 54 8 90 7C110 6.500 121 13 135 24C158 24 178 27 188 35" stroke="#5fb898" strokeWidth="1.400" strokeLinecap="round" />
        <path d="M49 25.500C62 15.500 76 11.500 93 11.200L94.500 25.500ZM98 11.200C110 11.800 118 17 127.500 25.500H99.500Z" fill="#16302a" />
        <path d="M70 25.500 80 12.700 86 11.700 77 25.500ZM106 25.500 105 12.200 109 13.200 111 25.500Z" fill="#fff" opacity="0.16" />
        <path d="M96.500 27C95 37 96 45 99 52M131 26C134 34 134 43 131 52" stroke="#063b2c" strokeWidth="1.100" />
        <path d="M101 32h9" stroke="#063b2c" strokeWidth="1.800" strokeLinecap="round" />
        <path d="M64 53H136" stroke="#063b2c" strokeWidth="2.500" />
        <path d="M7 26.500C14 24.500 22 24.500 30 25" stroke="#063b2c" strokeWidth="2.600" strokeLinecap="round" />
        <path d="M8 35.500 18 34" stroke="#c4281c" strokeWidth="2.800" strokeLinecap="round" />
        <ellipse cx="183" cy="35.500" rx="5.200" ry="3.800" transform="rotate(32 183 35.500)" fill="#fff6d6" stroke="#063b2c" strokeWidth="1" />
        {[42.5, 157.5].map((x) => (
          <g key={x} className="car-wheel" style={{ transformOrigin: `${x}px 50px` }}>
            <circle cx={x} cy="50" r="13.500" fill="#10231c" /><circle cx={x} cy="50" r="9" fill="#d9e2dd" />
            {[0, 72, 144, 216, 288].map((a) => <path key={a} d={`M${x} 47.500 ${x - 2.6} 42h5.2z`} transform={`rotate(${a + 36} ${x} 50)`} fill="#10231c" />)}
            <circle cx={x} cy="50" r="1.800" fill="#0a5c43" />
          </g>
        ))}
      </svg>
    </div>
  );
}

/** Sun and low hills behind the bridge. They move slower than the road, so the scene has depth. */
export function Hills() {
  return (
    <div aria-hidden="true" className="hills">
      <span className="sun" />
      <svg className="hill" viewBox="0 0 1600 220" preserveAspectRatio="none"><path d="M0 220V130Q180 40 380 118T760 96T1130 120T1600 70V220Z" fill="#f7b712" /></svg>
    </div>
  );
}

export function Mark({ size = 34 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" className="shrink-0">
      <path fill="currentColor" d="M1 7h30v6h-1.500v13h-4.500v-4a4 4 0 0 0-8 0v4h-2v-4a4 4 0 0 0-8 0v4H2.500V13H1z" />
    </svg>
  );
}
