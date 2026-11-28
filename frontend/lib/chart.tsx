/**
 * Shared chart settings.
 *
 * Colours: a fixed categorical order (blue, orange, aqua, yellow, magenta), checked with a
 * colour-vision-deficiency validator for both light and dark mode. Each agent gets its colour
 * from its id, so "good-agent" is the same colour on every chart and filtering never repaints it.
 */

export const SERIES_COLORS = [
  "var(--series-1)",
  "var(--series-2)",
  "var(--series-3)",
  "var(--series-4)",
  "var(--series-5)",
] as const;

/** Stable colour for an agent (by id, not by its position in the current chart). */
export function agentColor(agentId: number): string {
  return SERIES_COLORS[(agentId - 1) % SERIES_COLORS.length];
}

/** Recessive axes and grid: text tokens, never series colours. */
export const AXIS_TICK = { fontSize: 12, fill: "var(--muted-foreground)" };

export const TOOLTIP_STYLE = {
  background: "var(--popover)",
  color: "var(--popover-foreground)",
  border: "1px solid var(--border)",
  borderRadius: 8,
  fontSize: 12,
};

/** Legend labels use the normal text colour; only the small swatch carries the series colour. */
export const legendText = (value: string) => <span style={{ color: "var(--foreground)" }}>{value}</span>;
