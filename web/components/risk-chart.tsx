"use client";

import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

const colors = { primary: "#176653", benchmark: "#475569", peer: "#1d4ed8", portfolio: "#9333ea" };

export type RiskSeriesKey = keyof typeof colors;

export function RiskChart({ points, series }: {
  points: ({ date: string } & Partial<Record<RiskSeriesKey, number>>)[];
  series: { key: RiskSeriesKey; label: string }[];
}) {
  return (
    <div className="h-72 min-w-0" aria-label="Growth of a starting value of 100">
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <LineChart data={points} margin={{ left: 0, right: 14, top: 10, bottom: 4 }}>
          <CartesianGrid vertical={false} stroke="#dce5e0" strokeDasharray="3 3" />
          <XAxis dataKey="date" tickFormatter={day => String(day).slice(5)} tick={{ fontSize: 11 }} minTickGap={24} />
          <YAxis width={48} domain={["auto", "auto"]} tick={{ fontSize: 11 }} />
          <Tooltip formatter={value => Number(value).toFixed(2)} />
          <Legend />
          {series.map(item => (
            <Line key={item.key} dataKey={item.key} name={item.label} stroke={colors[item.key]} strokeWidth={item.key === "portfolio" ? 3 : 2}
              strokeDasharray={item.key === "benchmark" ? "5 3" : undefined} dot={false} isAnimationActive={false} />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
