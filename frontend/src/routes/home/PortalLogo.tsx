/* Official-style multi-part vector logo lockup for the Nyaya Setu Grievance Redressal Portal.
   Pure crisp SVG so it scales sharply at any DPI and works offline without extra asset requests. */

export function NyayaSealLeft({ size = 46 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      aria-hidden="true"
      className="shrink-0"
    >
      {/* Civic Justice & Pillar Emblem (original mark for Nyaya Setu) */}
      <circle cx="32" cy="30" r="21" stroke="#374151" strokeWidth="1.8" strokeDasharray="3 2" />
      <circle cx="32" cy="30" r="17" fill="#f9fafb" stroke="#374151" strokeWidth="1.4" />
      {/* Pillars */}
      <path d="M22 39h20M24 39V27M32 39V24M40 39V27M21 27h22" stroke="#1f2937" strokeWidth="2.1" strokeLinecap="round" />
      {/* Balance beam & scales */}
      <path d="M24 22h16M32 18v6" stroke="#1f2937" strokeWidth="2" strokeLinecap="round" />
      <path d="M24 22l-3 5h6l-3-5zM40 22l-3 5h6l-3-5z" fill="#374151" />
      {/* Base */}
      <path d="M20 42h24" stroke="#1f2937" strokeWidth="2.2" strokeLinecap="round" />
      <text x="32" y="57" textAnchor="middle" fill="#1f2937" fontSize="8.2" fontWeight="700" letterSpacing="0.3">
        न्याय सेतु
      </text>
    </svg>
  );
}

export function GoldenDistrictSeal({ size = 54 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 80 80"
      fill="none"
      aria-hidden="true"
      className="shrink-0"
    >
      <defs>
        <radialGradient id="nsGoldGrad" cx="50%" cy="45%" r="55%">
          <stop offset="0%" stopColor="#fde047" />
          <stop offset="68%" stopColor="#f59e0b" />
          <stop offset="100%" stopColor="#d97706" />
        </radialGradient>
      </defs>
      {/* Outer scalloped sunburst ring */}
      <circle cx="40" cy="40" r="37" fill="url(#nsGoldGrad)" />
      <circle cx="40" cy="40" r="34" fill="none" stroke="#fef3c7" strokeWidth="1.6" strokeDasharray="3.2 2.4" />
      <circle cx="40" cy="40" r="28" fill="none" stroke="#b45309" strokeWidth="1.2" />
      <circle cx="40" cy="40" r="25" fill="#fffbeb" fillOpacity="0.35" stroke="#ffffff" strokeWidth="1.2" />
      {/* Inner arch bridge & lotus rays representing Nanded / Nyaya Setu */}
      <path d="M24 47h32" stroke="#92400e" strokeWidth="2.6" strokeLinecap="round" />
      <path d="M25 47c0-7.5 6.8-13.5 15-13.5S55 39.5 55 47" stroke="#b45309" strokeWidth="2.4" fill="#fde68a" fillOpacity="0.55" />
      <path d="M31 47c0-4.4 4-8 9-8s9 3.6 9 8" stroke="#92400e" strokeWidth="2" fill="none" />
      {/* Rising rays / lamp flame above bridge */}
      <path d="M40 20c2.8 4.4 4 7 4 9a4 4 0 1 1-8 0c0-2 1.2-4.6 4-9z" fill="#b45309" />
      <path d="M29 24l3 5M51 24l-3 5M22 33l5 3M58 33l-5 3" stroke="#b45309" strokeWidth="2" strokeLinecap="round" />
      {/* Bottom ribbon dots */}
      <circle cx="31" cy="54" r="1.8" fill="#92400e" />
      <circle cx="40" cy="56" r="2.1" fill="#92400e" />
      <circle cx="49" cy="54" r="1.8" fill="#92400e" />
    </svg>
  );
}

export function NyayaWordBadge() {
  return (
    <svg
      width="86"
      height="46"
      viewBox="0 0 112 58"
      fill="none"
      aria-hidden="true"
      className="hidden shrink-0 sm:block"
    >
      {/* Subtle stylized saffron-green-blue arch accent matching official portal right badge */}
      <path d="M62 12c14 0 28 7 35 19" stroke="#f97316" strokeWidth="3.5" strokeLinecap="round" />
      <path d="M64 18c11 0 22 5.2 28 14.5" stroke="#16a34a" strokeWidth="2.8" strokeLinecap="round" />
      <path d="M66 23.5c8.5 0 16.5 3.6 21 10.5" stroke="#1d4ed8" strokeWidth="2.2" strokeLinecap="round" />
      <text x="6" y="29" fill="#0f7a5a" fontSize="22" fontWeight="800">
        न्याय
      </text>
      <text x="20" y="51" fill="#ea580c" fontSize="21" fontWeight="800">
        सेतु
      </text>
      <circle cx="96" cy="44" r="3" fill="#0f7a5a" />
      <path d="M12 55h76" stroke="#16a34a" strokeWidth="2" strokeLinecap="round" strokeOpacity="0.6" />
    </svg>
  );
}

export function PortalLogoLockup({ title, subtitle }: { title: string; subtitle: string }) {
  return (
    <div className="flex items-center gap-2.5 sm:gap-3.5">
      <div className="hidden sm:block">
        <NyayaSealLeft size={48} />
      </div>
      <GoldenDistrictSeal size={54} />
      <div className="leading-tight">
        <div className="text-[15px] font-extrabold tracking-tight text-[#111827] sm:text-[18px]">
          {title}
        </div>
        <div className="text-[12px] font-medium text-[#374151] sm:text-[13px]">
          {subtitle}
        </div>
      </div>
      <div className="ml-1 border-l border-[#e5e7eb] pl-2.5">
        <NyayaWordBadge />
      </div>
    </div>
  );
}
