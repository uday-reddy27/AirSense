/** Three air currents and a green sensor dot. Same drawing as public/favicon.svg. */
export default function Logo({ size = 36 }) {
  return (
    <svg className="logo" width={size} height={size} viewBox="0 0 64 64" aria-hidden>
      <rect width="64" height="64" rx="15" fill="#141a24" />
      <g fill="none" stroke="#fff" strokeWidth="6" strokeLinecap="round" strokeLinejoin="round">
        <path d="M12 21c8-8 16 6 25 1s9-6 15-3M12 34c8-8 16 6 25 1s9-6 15-3M12 47c6-6 11-1 17 1" />
      </g>
      <circle cx="44" cy="47" r="5" fill="#00e676" />
    </svg>
  );
}
