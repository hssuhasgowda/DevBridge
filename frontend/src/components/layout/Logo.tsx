export function LogoMark({ className = 'size-8' }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden>
      <rect width="32" height="32" rx="9" fill="url(#dbg)" />
      <path d="M8 21V11m16 10V11M8 16h16" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" />
      <circle cx="16" cy="16" r="3" fill="#fff" />
      <defs>
        <linearGradient id="dbg" x1="0" y1="0" x2="32" y2="32">
          <stop stopColor="#6d5ceb" />
          <stop offset="1" stopColor="#4c37bd" />
        </linearGradient>
      </defs>
    </svg>
  )
}
