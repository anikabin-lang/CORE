/**
 * A drawn section of a mid-rise under construction: grid, columns, slabs, a crane and
 * the core in safety amber. Pure SVG, no assets. Used where the brand needs presence
 * without the 3D scene (sign-in, errors, invitations).
 */
export function Blueprint({ className }: { className?: string }) {
  const slabs = [70, 110, 150, 190, 230, 270, 310];
  const cols = [70, 130, 190, 250, 310];
  return (
    <svg
      className={className}
      viewBox="0 0 400 380"
      role="img"
      aria-label="Line drawing of a building section under construction"
    >
      <g stroke="currentColor" fill="none" strokeWidth="1">
        <g opacity="0.12">
          {Array.from({ length: 11 }, (_, i) => (
            <path key={`v${i}`} d={`M${20 + i * 36} 20V360`} />
          ))}
          {Array.from({ length: 10 }, (_, i) => (
            <path key={`h${i}`} d={`M20 ${20 + i * 38}H380`} />
          ))}
        </g>
        <path d="M20 350H380" opacity="0.6" />
        {cols.map((x) => (
          <path key={`c${x}`} d={`M${x} 350V${x === 190 ? 50 : 70}`} opacity="0.85" />
        ))}
        {slabs.map((y) => (
          <path key={`s${y}`} d={`M60 ${y}H320`} strokeWidth={y === 70 ? 1 : 1.6} />
        ))}
        <path d="M60 70H320" strokeDasharray="4 4" opacity="0.6" />
        {/* scaffold */}
        <g opacity="0.45">
          <path d="M330 350V110M345 350V110" />
          {[130, 170, 210, 250, 290, 330].map((y) => (
            <path key={`sc${y}`} d={`M330 ${y}H345M330 ${y}L345 ${y - 40}`} />
          ))}
        </g>
        {/* crane */}
        <g opacity="0.7">
          <path d="M40 350V30M48 350V30" />
          {Array.from({ length: 16 }, (_, i) => (
            <path key={`cr${i}`} d={`M40 ${350 - i * 20}L48 ${330 - i * 20}`} />
          ))}
          <path d="M20 30H250M44 30L250 30M44 22L250 30M20 30L44 22" />
          <path d="M210 30V96" strokeDasharray="2 3" />
          <path d="M204 96h12" />
        </g>
        {/* dimension line */}
        <g opacity="0.5" fontFamily="ui-monospace, monospace">
          <path d="M360 70V350M356 70h8M356 350h8" />
        </g>
      </g>
      <rect x="178" y="190" width="24" height="160" fill="#d4901f" />
      <text
        x="368"
        y="214"
        fill="currentColor"
        opacity="0.55"
        fontSize="9"
        fontFamily="ui-monospace, monospace"
        letterSpacing="1.5"
        transform="rotate(90 368 214)"
      >
        SECTION A–A
      </text>
    </svg>
  );
}
