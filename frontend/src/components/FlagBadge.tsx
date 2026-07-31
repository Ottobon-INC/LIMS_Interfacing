import React from "react";

interface FlagBadgeProps {
  flag?: string | null;
  showNormal?: boolean;
}

/**
 * Displays a colored badge for analyzer result flags.
 * H/HH = elevated (orange/red), L/LL = low (blue), A = abnormal, null = normal (green)
 */
export const FlagBadge: React.FC<FlagBadgeProps> = ({ flag, showNormal = true }) => {
  if (!flag || flag === "") {
    if (!showNormal) return null;
    return <span className="flag-badge normal">Normal</span>;
  }

  const upper = flag.toUpperCase();

  if (upper === "HH" || upper === "LL") {
    return <span className="flag-badge critical">{upper} ⚠</span>;
  }
  if (upper === "H" || upper === "A") {
    return <span className="flag-badge high">{upper}</span>;
  }
  if (upper === "L") {
    return <span className="flag-badge low">{upper}</span>;
  }

  return <span className="flag-badge normal">{flag}</span>;
};
