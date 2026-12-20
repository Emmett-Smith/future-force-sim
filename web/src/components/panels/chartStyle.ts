import { INK } from "../../lib/colors";

export const axisProps = { stroke: INK.axis, tick: { fill: INK.muted, fontSize: 11 }, tickLine: false };
export const tooltipStyle = {
  contentStyle: { background: "#1b2129", border: "1px solid #3a4452", fontSize: 12, borderRadius: 4 },
  labelStyle: { color: INK.secondary },
  itemStyle: { color: INK.primary },
  cursor: { fill: "rgba(120,160,220,0.08)" },
};

