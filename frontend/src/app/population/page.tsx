"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { SectionHeading } from "../components/ScientificUI";
import { Callout } from "../components/ui/Callout";
import { apiUrl } from "@/lib/api";

interface Cand {
  toi_id: number;
  pl_name: string;
  radius: number;
  period: number;
  disposition: string;
  size_class: string | null;
  thermal_class: string | null;
  type_label: string | null;
}

interface Population {
  candidates: Cand[];
  reference_confirmed: [number, number][];
  reference_note: string;
  definitions: {
    size_classes: { key: string; label: string; min_radius_earth: number; max_radius_earth: number }[];
    thermal_classes: { key: string; label: string; min_teq_k: number; max_teq_k: number | null }[];
    notes: string[];
  };
}

const COLORS: Record<string, string> = {
  earth_size: "#34d399",
  super_earth: "#60a5fa",
  neptune_size: "#a78bfa",
  jupiter_size: "#f59e0b",
  very_large: "#f87171",
  not_planet_sized: "#9ca3af",
};

// log axes
const W = 760, H = 460, L = 56, R = 16, T = 12, B = 40;
const X_MIN = 0.3, X_MAX = 1000, Y_MIN = 0.3, Y_MAX = 40;
const lx = (p: number) => L + ((Math.log10(p) - Math.log10(X_MIN)) / (Math.log10(X_MAX) - Math.log10(X_MIN))) * (W - L - R);
const ly = (r: number) => H - B - ((Math.log10(r) - Math.log10(Y_MIN)) / (Math.log10(Y_MAX) - Math.log10(Y_MIN))) * (H - B - T);

export default function PopulationPage() {
  const [data, setData] = useState<Population | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [size, setSize] = useState<string | null>(null);
  const [thermal, setThermal] = useState<string | null>(null);
  const [showRef, setShowRef] = useState(true);
  const [hover, setHover] = useState<Cand | null>(null);

  useEffect(() => {
    fetch(apiUrl("/api/v1/population"))
      .then(r => (r.ok ? r.json() : Promise.reject(new Error(`Backend returned ${r.status}`))))
      .then(setData)
      .catch(e => setError(e instanceof Error ? e.message : "Could not load"));
  }, []);

  const shown = useMemo(
    () => (data?.candidates ?? []).filter(c => (!size || c.size_class === size) && (!thermal || c.thermal_class === thermal)),
    [data, size, thermal],
  );

  const table = useMemo(() => {
    const m: Record<string, number> = {};
    (data?.candidates ?? []).forEach(c => { if (c.type_label) m[c.type_label] = (m[c.type_label] ?? 0) + 1; });
    return Object.entries(m).sort((a, b) => b[1] - a[1]);
  }, [data]);

  const edges = data?.definitions.size_classes.map(s => s.max_radius_earth) ?? [];

  return (
    <div className="animate-fadeIn">
      <SectionHeading
        eyebrow="POPULATION"
        title="Planet types"
        description="Candidates grouped by conventional size and temperature classes, shown against confirmed transiting planets. A type is what a candidate would be if it is a planet; it is not a claim that it is one."
      />
      {error && <Callout tone="critical" title="Backend unavailable">{error}</Callout>}
      {data && (
        <div className="grid gap-6 lg:grid-cols-[1fr_280px]">
          <div className="surface-card p-4">
            <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
              <button onClick={() => setSize(null)} className={`rounded-md border px-2.5 py-1 cursor-pointer ${size === null ? "border-accent/40 bg-accent/10 text-accent" : "border-border bg-surface-2 text-ink"}`}>All sizes</button>
              {data.definitions.size_classes.map(s => (
                <button key={s.key} onClick={() => setSize(size === s.key ? null : s.key)}
                  className={`rounded-md border px-2.5 py-1 cursor-pointer ${size === s.key ? "border-accent/40 bg-accent/10 text-accent" : "border-border bg-surface-2 text-ink"}`}>
                  <i style={{ background: COLORS[s.key] }} className="mr-1.5 inline-block h-2 w-2 rounded-full" />{s.label}
                </button>
              ))}
              <span className="mx-1 text-muted">|</span>
              {data.definitions.thermal_classes.map(t => (
                <button key={t.key} onClick={() => setThermal(thermal === t.key ? null : t.key)}
                  className={`rounded-md border px-2.5 py-1 cursor-pointer ${thermal === t.key ? "border-accent/40 bg-accent/10 text-accent" : "border-border bg-surface-2 text-ink"}`}>{t.label}</button>
              ))}
              <label className="ml-auto flex items-center gap-1.5 text-muted">
                <input type="checkbox" checked={showRef} onChange={e => setShowRef(e.target.checked)} /> confirmed planets
              </label>
            </div>
            <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Planet radius against orbital period">
              {edges.map(e => (
                <g key={e}>
                  <line x1={L} x2={W - R} y1={ly(e)} y2={ly(e)} stroke="currentColor" strokeOpacity={0.18} strokeDasharray="3 4" />
                  <text x={L - 6} y={ly(e) + 3} fontSize={10} textAnchor="end" fill="currentColor" opacity={0.6}>{e}</text>
                </g>
              ))}
              {[0.5, 1, 10, 100, 1000].map(p => (
                <g key={p}>
                  <line x1={lx(p)} x2={lx(p)} y1={T} y2={H - B} stroke="currentColor" strokeOpacity={0.1} />
                  <text x={lx(p)} y={H - B + 14} fontSize={10} textAnchor="middle" fill="currentColor" opacity={0.6}>{p}</text>
                </g>
              ))}
              <text x={(L + W - R) / 2} y={H - 6} fontSize={11} textAnchor="middle" fill="currentColor" opacity={0.7}>Orbital period (days)</text>
              <text x={12} y={(T + H - B) / 2} fontSize={11} textAnchor="middle" fill="currentColor" opacity={0.7} transform={`rotate(-90 12 ${(T + H - B) / 2})`}>Radius (R⊕)</text>
              {showRef && data.reference_confirmed.map(([r, p], i) => (
                r >= Y_MIN && r <= Y_MAX && p >= X_MIN && p <= X_MAX
                  ? <circle key={i} cx={lx(p)} cy={ly(r)} r={1.3} fill="currentColor" opacity={0.18} /> : null
              ))}
              {shown.map(c => (
                c.radius >= Y_MIN && c.radius <= Y_MAX && c.period >= X_MIN && c.period <= X_MAX ? (
                  <circle key={c.toi_id} cx={lx(c.period)} cy={ly(c.radius)} r={3.2}
                    fill={COLORS[c.size_class ?? "not_planet_sized"]} opacity={0.85}
                    onMouseEnter={() => setHover(c)} onMouseLeave={() => setHover(null)} />
                ) : null
              ))}
            </svg>
            <div className="mt-2 min-h-[2.5rem] text-xs text-muted">
              {hover ? (
                <span>
                  <Link href={`/candidates/${hover.toi_id}`} className="font-semibold text-ink hover:text-accent">{hover.pl_name}</Link>
                  {" "}· {hover.type_label ?? "type unknown"} · {hover.radius.toFixed(2)} R⊕ · {hover.period.toFixed(2)} d · {hover.disposition}
                </span>
              ) : `${shown.length} candidates shown. Hover a point; grey dots are confirmed transiting planets (${data.reference_note})`}
            </div>
          </div>

          <div className="surface-card p-4 text-xs">
            <h3 className="panel-title mb-2">Candidates by type</h3>
            <div className="flex flex-col gap-1.5 font-mono">
              {table.map(([label, n]) => (
                <div key={label} className="flex justify-between border-b border-border pb-1">
                  <span className="text-ink">{label}</span><span className="text-muted">{n}</span>
                </div>
              ))}
            </div>
            <p className="mt-3 text-[10px] leading-relaxed text-muted">
              Size: {data.definitions.size_classes.map(s => `${s.label} ${s.min_radius_earth}–${s.max_radius_earth} R⊕`).join("; ")}.
              Temperature (zero-albedo equilibrium): {data.definitions.thermal_classes.map(t => `${t.label} ${t.min_teq_k}${t.max_teq_k ? `–${t.max_teq_k}` : "+"} K`).join("; ")}.
              {" "}{data.definitions.notes.join(" ")}
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
