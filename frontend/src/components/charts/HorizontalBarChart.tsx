import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

export interface BarDatum {
  label: string;
  value: number;
}

const NAVY = "#2f4c7d"; // navy-600: single series → one hue, no legend (the card title names the series)

/**
 * Single-series horizontal bar chart (categorical labels read best horizontally on small screens).
 * Thin bars with 4px rounded data ends, recessive grid, per-bar hover tooltip, and a table view.
 */
export function HorizontalBarChart({ data, valueLabel, height }: { data: BarDatum[]; valueLabel: string; height?: number }) {
  const [asTable, setAsTable] = useState(false);
  const chartHeight = height ?? Math.max(160, data.length * 34 + 30);

  return (
    <div>
      <div className="mb-2 flex justify-end">
        <button type="button" onClick={() => setAsTable((v) => !v)} className="text-xs font-medium text-navy-700 hover:underline">
          {asTable ? "Show chart" : "Show as table"}
        </button>
      </div>
      {asTable ? (
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-slate-200 text-left text-xs text-slate-500">
              <th className="py-1.5 font-medium">Category</th>
              <th className="py-1.5 text-right font-medium">{valueLabel}</th>
            </tr>
          </thead>
          <tbody>
            {data.map((d) => (
              <tr key={d.label} className="border-b border-slate-100">
                <td className="py-1.5 text-slate-700">{d.label}</td>
                <td className="py-1.5 text-right text-slate-900 tabular-nums">{d.value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div style={{ height: chartHeight }} role="img" aria-label={`${valueLabel} by category: ${data.map((d) => `${d.label} ${d.value}`).join(", ")}`}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 0 }} barCategoryGap={8}>
              <CartesianGrid horizontal={false} stroke="#e2e8f0" strokeDasharray="0" />
              <XAxis type="number" allowDecimals={false} domain={[0, (max: number) => Math.max(max, 1)]} tick={{ fontSize: 11, fill: "#64748b" }} axisLine={false} tickLine={false} />
              <YAxis type="category" dataKey="label" width={96} tick={{ fontSize: 12, fill: "#334155" }} axisLine={false} tickLine={false} />
              <Tooltip
                cursor={{ fill: "#f1f5f9" }}
                contentStyle={{ borderRadius: 6, border: "1px solid #e2e8f0", fontSize: 12, boxShadow: "0 4px 12px rgb(15 23 42 / 0.08)" }}
                labelStyle={{ color: "#0f172a", fontWeight: 600 }}
                itemStyle={{ color: "#334155" }}
                formatter={(value) => [value, valueLabel]}
              />
              <Bar dataKey="value" fill={NAVY} radius={[0, 4, 4, 0]} maxBarSize={18} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
