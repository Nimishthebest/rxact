/** The capsule from icon.svg, in the theme's own two colours. */
export function Mark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="5 5 24 24" aria-hidden="true">
      <g transform="rotate(-45 17 17)">
        <path d="M17 9h7a8 8 0 0 1 0 16h-7z" className="fill-coral" />
        <path d="M17 9h-7a8 8 0 0 0 0 16h7z" className="fill-berry" />
      </g>
    </svg>
  );
}
