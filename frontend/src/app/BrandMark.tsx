/** The CORE mark: a building section drawn as structure (core, slabs, columns). */
export function BrandMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 28 28" aria-hidden="true" focusable="false">
      <rect
        x="0.5"
        y="0.5"
        width="27"
        height="27"
        fill="none"
        stroke="currentColor"
        opacity="0.35"
      />
      <path d="M6 22V9M22 22V9M14 22V6" stroke="currentColor" strokeWidth="1.4" />
      <path d="M4 22h20M5 17h18M5 12.5h18M5 8.5h18" stroke="currentColor" strokeWidth="1.4" />
      <rect x="11.5" y="12.5" width="5" height="9.5" fill="#d4901f" />
    </svg>
  );
}
