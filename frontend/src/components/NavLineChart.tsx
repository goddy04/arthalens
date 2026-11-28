"use client";

import { useMemo, useState } from "react";

interface NavPoint {
  date: string;
  nav: string;
}

interface NavLineChartProps {
  points: NavPoint[];
  period: "1y" | "3y" | "5y" | "10y" | "max";
  onChangePeriod: (p: "1y" | "3y" | "5y" | "10y" | "max") => void;
  loading?: boolean;
}

export function NavLineChart({
  points,
  period,
  onChangePeriod,
  loading = false,
}: NavLineChartProps) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  const sampled = useMemo(() => {
    if (points.length <= 240) return points;
    const step = Math.ceil(points.length / 240);
    const out: NavPoint[] = [];
    for (let i = 0; i < points.length; i += step) {
      out.push(points[i]);
    }
    if (out[out.length - 1] !== points[points.length - 1]) {
      out.push(points[points.length - 1]);
    }
    return out;
  }, [points]);

  const width = 760;
  const height = 240;
  const padX = 12;
  const padY = 18;

  const { pathD, areaD, coords, minVal, maxVal, pctChange } = useMemo(() => {
    if (sampled.length < 2) {
      return {
        pathD: "",
        areaD: "",
        coords: [] as { x: number; y: number }[],
        minVal: 0,
        maxVal: 0,
        pctChange: null as number | null,
      };
    }
    const nums = sampled.map((p) => Number(p.nav));
    const min = Math.min(...nums);
    const max = Math.max(...nums);
    const range = max - min || 1;

    const pts = nums.map((val, idx) => {
      const x = padX + (idx / (nums.length - 1)) * (width - padX * 2);
      const y = height - padY - ((val - min) / range) * (height - padY * 2);
      return { x, y };
    });

    const d = pts
      .map((pt, i) => `${i === 0 ? "M" : "L"}${pt.x.toFixed(1)},${pt.y.toFixed(1)}`)
      .join(" ");
    const area = `${d} L${pts[pts.length - 1].x.toFixed(1)},${height - padY} L${pts[0].x.toFixed(1)},${height - padY} Z`;
    const first = nums[0];
    const last = nums[nums.length - 1];
    const change = first > 0 ? ((last - first) / first) * 100 : null;
    return { pathD: d, areaD: area, coords: pts, minVal: min, maxVal: max, pctChange: change };
  }, [sampled]);

  const activePoint =
    hoverIdx !== null && sampled[hoverIdx]
      ? sampled[hoverIdx]
      : sampled[sampled.length - 1];
  const positive = pctChange === null || pctChange >= 0;

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-xs font-medium text-slate-500">
            Historical NAV {activePoint ? `(${activePoint.date})` : ""}
          </div>
          <div className="mt-0.5 flex items-baseline gap-2.5">
            <span className="text-xl font-semibold text-slate-900">
              {activePoint ? `₹${Number(activePoint.nav).toFixed(4)}` : "Unavailable"}
            </span>
            {pctChange !== null && (
              <span
                className={`text-xs font-medium ${
                  positive ? "text-emerald-700" : "text-rose-700"
                }`}
              >
                {positive ? "+" : ""}
                {pctChange.toFixed(2)}% ({period.toUpperCase()})
              </span>
            )}
          </div>
        </div>

        <div className="flex gap-1 rounded-xl bg-slate-100 p-1">
          {(["1y", "3y", "5y", "10y", "max"] as const).map((p) => (
            <button
              key={p}
              type="button"
              onClick={() => onChangePeriod(p)}
              className={`rounded-lg px-2.5 py-1 text-xs font-medium uppercase transition ${
                period === p
                  ? "bg-white text-slate-900 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              {p}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-4">
        {loading ? (
          <div className="flex h-60 items-center justify-center text-xs text-slate-500">
            Loading cached historical NAVs...
          </div>
        ) : sampled.length < 2 ? (
          <div className="flex h-60 items-center justify-center text-xs text-slate-500">
            Historical NAV points unavailable for this period.
          </div>
        ) : (
          <svg
            viewBox={`0 0 ${width} ${height}`}
            className="h-60 w-full select-none"
            onMouseLeave={() => setHoverIdx(null)}
            onMouseMove={(e) => {
              const rect = e.currentTarget.getBoundingClientRect();
              const relX = (e.clientX - rect.left) / rect.width;
              const idx = Math.max(
                0,
                Math.min(sampled.length - 1, Math.round(relX * (sampled.length - 1))),
              );
              setHoverIdx(idx);
            }}
          >
            <defs>
              <linearGradient id="navFill" x1="0" x2="0" y1="0" y2="1">
                <stop
                  offset="0%"
                  stopColor={positive ? "#059669" : "#e11d48"}
                  stopOpacity="0.20"
                />
                <stop
                  offset="100%"
                  stopColor={positive ? "#059669" : "#e11d48"}
                  stopOpacity="0.01"
                />
              </linearGradient>
            </defs>
            <path d={areaD} fill="url(#navFill)" />
            <path
              d={pathD}
              fill="none"
              stroke={positive ? "#047857" : "#be123c"}
              strokeWidth="2.2"
              strokeLinejoin="round"
            />
            {hoverIdx !== null && coords[hoverIdx] && (
              <>
                <line
                  x1={coords[hoverIdx].x}
                  x2={coords[hoverIdx].x}
                  y1={padY}
                  y2={height - padY}
                  stroke="#94a3b8"
                  strokeDasharray="3 3"
                />
                <circle
                  cx={coords[hoverIdx].x}
                  cy={coords[hoverIdx].y}
                  r="4.5"
                  fill={positive ? "#047857" : "#be123c"}
                  stroke="#ffffff"
                  strokeWidth="2"
                />
              </>
            )}
          </svg>
        )}
      </div>

      {sampled.length >= 2 && (
        <div className="mt-2 flex items-center justify-between text-[11px] text-slate-500">
          <span>
            Range: ₹{minVal.toFixed(2)} – ₹{maxVal.toFixed(2)}
          </span>
          <span>
            {sampled[0].date} → {sampled[sampled.length - 1].date}
          </span>
        </div>
      )}
    </div>
  );
}
