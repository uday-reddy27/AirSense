/** Three air lines in the AQI colours, ending in a sensor block. Same drawing as public/favicon.svg. */
export default function Logo({ size = 34 }) {
  return (
    <svg className="logo" width={size} height={size} viewBox="0 0 64 64" aria-hidden>
      <path fill="#0d1117" d="M0 0h64v64H0z" />
      <path fill="#2fd27a" d="M12 14h32v8H12z" />
      <path fill="#f5c518" d="M20 28h32v8H20z" />
      <path fill="#f0384a" d="M12 42h24v8H12zM42 42h8v8h-8z" />
    </svg>
  );
}
