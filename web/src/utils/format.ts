export interface GapDisplay {
  text: string;
  overlapTooltip?: string;
}

export function formatGapDisplay(gapMeters: number, decimals = 3): GapDisplay {
  if (gapMeters < 0) {
    const overlap = Math.abs(gapMeters).toFixed(decimals);
    return {
      text: "0 m (collision)",
      overlapTooltip: `Collision overlap: ${overlap} m (raw min gap ${gapMeters.toFixed(decimals)} m)`,
    };
  }
  return {
    text: `${gapMeters.toFixed(decimals)} m`,
  };
}
