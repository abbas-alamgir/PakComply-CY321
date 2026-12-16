/**
 * Recharts needs literal colour values, so these mirror tokens.css.
 * Keep the two files in sync; never hard-code chart colours in a view.
 */
export const chartTheme = {
  series: '#5B00C9',        // --color-primary
  seriesSoft: '#BDBBFA',    // --color-lavender-light
  axisText: '#66666B',      // --color-body
  axisLine: '#E8E8E4',      // --color-border
  tooltipBg: '#FFFFFF',     // --color-surface
  tooltipBorder: '#E8E8E4', // --color-border
  tooltipRadius: 12,
  fontSize: 12,
} as const;
