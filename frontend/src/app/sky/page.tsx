"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { SectionHeading } from "../components/ScientificUI";
import { Callout } from "../components/ui/Callout";
import { apiUrl } from "@/lib/api";

interface Item {
  toi_id: number;
  pl_name: string;
  tic_id: number | null;
  ra: number | null;
  dec: number | null;
  disposition: string;
  radius: number | null;
  period: number | null;
  size_class: string | null;
  thermal_class: string | null;
  type_label: string | null;
  checks_flagged: number | null;
  checks_checkable: number | null;
  health_grade: string | null;
  survey: string | null;
  survey_label: string | null;
  image_url: string | null;
}

interface GridResponse {
  items: Item[];
  n: number;
  with_image: number;
  fov_arcmin: number;
  tess_pixel_arcsec: number;
}

const SIZE_COLORS: Record<string, string> = {
  earth_size: "#34d399", super_earth: "#60a5fa", neptune_size: "#a78bfa",
  jupiter_size: "#f59e0b", very_large: "#f87171", not_planet_sized: "#9ca3af",
};
const SORTS: { key: string; label: string; get: (i: Item) => number | string | null }[] = [
  { key: "toi", label: "TOI ID", get: i => i.toi_id },
  { key: "radius", label: "Radius", get: i => i.radius },
  { key: "period", label: "Period", get: i => i.period },
  { key: "ra", label: "RA", get: i => i.ra },
  { key: "dec", label: "Dec", get: i => i.dec },
  { key: "flags", label: "Checks flagged", get: i => i.checks_flagged },
  { key: "survey", label: "Survey", get: i => i.survey_label },
];

// scatter geometry (log axes), same ranges as the Planet Types page
const W = 340, H = 250, L = 38, R = 8, T = 8, B = 28;
const lx = (p: number) => L + ((Math.log10(p) - Math.log10(0.3)) / (Math.log10(1000) - Math.log10(0.3))) * (W - L - R);
const ly = (r: number) => H - B - ((Math.log10(r) - Math.log10(0.3)) / (Math.log10(40) - Math.log10(0.3))) * (H - B - T);

function csvOf(rows: Item[]) {
  const head = ["toi_id", "tic_id", "ra_deg", "dec_deg", "radius_earth", "period_d", "type", "checks_flagged", "survey", "disposition"];
  const body = rows.map(i => [i.toi_id, i.tic_id, i.ra?.toFixed(5), i.dec?.toFixed(5), i.radius?.toFixed(3), i.period?.toFixed(4),
    i.type_label, i.checks_flagged, i.survey_label, i.disposition].map(v => (v == null ? "" : `"${String(v).replace(/"/g, '""')}"`)).join(","));
  return [head.join(","), ...body].join("\n");
}

function Cell({ it, selected, hot, onClick, onHover }: {
  it: Item; selected: boolean; hot: boolean; onClick: (e: React.MouseEvent) => void; onHover: (on: boolean) => void;
}) {
  return (
    <div
      onClick={onClick}
      onMouseEnter={() => onHover(true)}
      onMouseLeave={() => onHover(false)}
      className={`relative aspect-square cursor-pointer overflow-hidden rounded-md border bg-black ${
        selected ? "border-accent ring-2 ring-accent" : hot ? "border-accent/70" : "border-border"
      }`}
      title={`${it.pl_name}${it.type_label ? " · " + it.type_label : ""}`}
    >
      {it.image_url ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={apiUrl(it.image_url)} alt={`Sky around ${it.pl_name}`} loading="lazy" className="absolute inset-0 h-full w-full object-cover" />
      ) : (
        <div className="absolute inset-0 flex items-center justify-center text-[10px] text-muted">no image yet</div>
      )}
      <svg viewBox="0 0 100 100" className="pointer-events-none absolute inset-0 h-full w-full">
        {/* target highlight at the field centre */}
        <circle cx={50} cy={50} r={6.5} fill="none" stroke="#000" strokeWidth={2.2} opacity={0.55} />
        <circle cx={50} cy={50} r={6.5} fill="none" stroke="#22d3ee" strokeWidth={1.2} />
        {[[0, -1], [0, 1], [-1, 0], [1, 0]].map(([dx, dy], i) => (
          <line key={i} x1={50 + dx * 8.5} y1={50 + dy * 8.5} x2={50 + dx * 13} y2={50 + dy * 13} stroke="#22d3ee" strokeWidth={1.2} />
        ))}
        {/* 60 arcsec scale bar on a 300 arcsec field */}
        <line x1={4} y1={95} x2={24} y2={95} stroke="#fff" strokeWidth={1.2} />
        <text x={4} y={92} fill="#fff" fontSize={5} stroke="#000" strokeWidth={1} paintOrder="stroke">60&quot;</text>
        <text x={96} y={9} fill="#fff" fontSize={5} textAnchor="end" stroke="#000" strokeWidth={1} paintOrder="stroke">N↑ E←</text>
      </svg>
      <div className="absolute left-1 top-1 rounded bg-black/65 px-1 py-0.5 font-mono text-[10px] font-semibold text-cyan-300">{it.pl_name}</div>
      <div className="absolute bottom-1 right-1 max-w-[70%] truncate rounded bg-black/65 px-1 py-0.5 font-mono text-[9px] text-white/90">
        {it.survey_label ?? "—"}
      </div>
      {it.size_class && <i style={{ background: SIZE_COLORS[it.size_class] }} className="absolute right-1 top-1 h-2 w-2 rounded-full" />}
    </div>
  );
}

export default function SkyAtlasPage() {
  const [data, setData] = useState<GridResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cols, setCols] = useState(6);
  const [size, setSize] = useState("");
  const [thermal, setThermal] = useState("");
  const [disp, setDisp] = useState("");
  const [survey, setSurvey] = useState("");
  const [q, setQ] = useState("");
  const [sortKey, setSortKey] = useState("toi");
  const [asc, setAsc] = useState(true);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [hover, setHover] = useState<number | null>(null);

  useEffect(() => {
    fetch(apiUrl("/api/v1/sky/grid"))
      .then(r => (r.ok ? r.json() : Promise.reject(new Error(`Backend returned ${r.status}`))))
      .then(setData)
      .catch(e => setError(e instanceof Error ? e.message : "Could not load"));
  }, []);

  const surveys = useMemo(() => Array.from(new Set((data?.items ?? []).map(i => i.survey_label).filter(Boolean))) as string[], [data]);

  const shown = useMemo(() => {
    const getter = SORTS.find(s => s.key === sortKey)!.get;
    const rows = (data?.items ?? []).filter(i =>
      (!size || i.size_class === size) && (!thermal || i.thermal_class === thermal) && (!disp || i.disposition === disp) &&
      (!survey || i.survey_label === survey) && (!q || i.pl_name.toLowerCase().includes(q.toLowerCase()) || String(i.tic_id ?? "").includes(q)));
    rows.sort((a, b) => {
      const x = getter(a), y = getter(b);
      if (x == null && y == null) return 0;
      if (x == null) return 1;           // unknown always last
      if (y == null) return -1;
      return (x < y ? -1 : x > y ? 1 : 0) * (asc ? 1 : -1);
    });
    return rows;
  }, [data, size, thermal, disp, survey, q, sortKey, asc]);

  const picked = useMemo(() => shown.filter(i => selected.has(i.toi_id)), [shown, selected]);

  const toggle = (id: number, e?: React.MouseEvent) => {
    setSelected(prev => {
      const next = new Set(e?.ctrlKey || e?.metaKey || e?.shiftKey ? prev : prev.size === 1 && prev.has(id) ? [] : prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  };

  const download = (rows: Item[], name: string) => {
    const url = URL.createObjectURL(new Blob([csvOf(rows)], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url; a.download = name; a.click();
    URL.revokeObjectURL(url);
  };

  const sel = "rounded-md border border-border bg-surface-2 px-2 py-1.5 text-xs text-ink";

  return (
    <div className="animate-fadeIn">
      <SectionHeading
        eyebrow="SKY ATLAS"
        title="Every candidate, in the sky"
        description="One finder chart per TOI from the newest survey that covers it, with the target ringed at the centre. Click cells to select (ctrl or shift to add); the plot and table follow the selection, like linked views in TOPCAT."
      />
      {error && <Callout tone="critical" title="Backend unavailable">{error}</Callout>}

      {data && (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <input value={q} onChange={e => setQ(e.target.value)} placeholder="Search TOI or TIC" className={`${sel} w-40`} />
            <select value={size} onChange={e => setSize(e.target.value)} className={sel} aria-label="Size class">
              <option value="">All sizes</option><option value="earth_size">Earth-size</option><option value="super_earth">Super-Earth</option>
              <option value="neptune_size">Neptune-size</option><option value="jupiter_size">Jupiter-size</option>
              <option value="very_large">Very large</option><option value="not_planet_sized">Not planet-sized</option>
            </select>
            <select value={thermal} onChange={e => setThermal(e.target.value)} className={sel} aria-label="Thermal class">
              <option value="">All temperatures</option><option value="cool">Cool</option><option value="warm">Warm</option><option value="hot">Hot</option>
            </select>
            <select value={disp} onChange={e => setDisp(e.target.value)} className={sel} aria-label="Disposition">
              <option value="">All dispositions</option>{["CP", "KP", "PC", "APC", "FP"].map(d => <option key={d} value={d}>{d}</option>)}
            </select>
            <select value={survey} onChange={e => setSurvey(e.target.value)} className={sel} aria-label="Survey">
              <option value="">All surveys</option>{surveys.map(s => <option key={s} value={s}>{s}</option>)}
            </select>
            <select value={sortKey} onChange={e => setSortKey(e.target.value)} className={sel} aria-label="Sort by">
              {SORTS.map(s => <option key={s.key} value={s.key}>Sort: {s.label}</option>)}
            </select>
            <button onClick={() => setAsc(a => !a)} className={`${sel} cursor-pointer`}>{asc ? "Ascending" : "Descending"}</button>
            <label className="ml-auto flex items-center gap-2 text-xs text-muted">
              Columns {cols}
              <input type="range" min={3} max={10} value={cols} onChange={e => setCols(Number(e.target.value))} />
            </label>
          </div>
          <div className="mb-3 flex flex-wrap items-center gap-3 font-mono text-2xs text-muted">
            <span>{shown.length} shown of {data.n}</span>
            <span>{data.with_image} of {data.n} have an image</span>
            <span>field {data.fov_arcmin}′ · TESS pixel {data.tess_pixel_arcsec}″</span>
            <button onClick={() => setSelected(new Set(shown.map(i => i.toi_id)))} className="cursor-pointer text-accent hover:underline">select all shown</button>
            <button onClick={() => setSelected(new Set())} className="cursor-pointer text-accent hover:underline">clear</button>
          </div>

          <div className="grid gap-4 xl:grid-cols-[1fr_380px]">
            <div className="grid gap-2" style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }}>
              {shown.map(it => (
                <Cell key={it.toi_id} it={it} selected={selected.has(it.toi_id)} hot={hover === it.toi_id}
                  onClick={e => toggle(it.toi_id, e)} onHover={on => setHover(on ? it.toi_id : null)} />
              ))}
              {shown.length === 0 && <div className="col-span-full p-8 text-center text-xs text-muted">No candidates match.</div>}
            </div>

            <div className="flex flex-col gap-4 xl:sticky xl:top-4 xl:self-start">
              <div className="surface-card p-3">
                <h3 className="panel-title mb-1">Radius against period</h3>
                <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Linked radius-period plot">
                  {[0.5, 1, 10, 100, 1000].map(p => (
                    <g key={p}>
                      <line x1={lx(p)} x2={lx(p)} y1={T} y2={H - B} stroke="currentColor" strokeOpacity={0.1} />
                      <text x={lx(p)} y={H - B + 12} fontSize={9} textAnchor="middle" fill="currentColor" opacity={0.6}>{p}</text>
                    </g>
                  ))}
                  {[1.25, 2, 6, 15, 22].map(r => (
                    <g key={r}>
                      <line x1={L} x2={W - R} y1={ly(r)} y2={ly(r)} stroke="currentColor" strokeOpacity={0.15} strokeDasharray="3 4" />
                      <text x={L - 4} y={ly(r) + 3} fontSize={9} textAnchor="end" fill="currentColor" opacity={0.6}>{r}</text>
                    </g>
                  ))}
                  <text x={(L + W - R) / 2} y={H - 3} fontSize={9} textAnchor="middle" fill="currentColor" opacity={0.7}>Period (d)</text>
                  {shown.filter(i => i.radius && i.period).map(i => {
                    const on = selected.has(i.toi_id), hot = hover === i.toi_id;
                    return (
                      <circle key={i.toi_id} cx={lx(i.period as number)} cy={ly(i.radius as number)} r={on || hot ? 5 : 2.4}
                        fill={SIZE_COLORS[i.size_class ?? "not_planet_sized"]} opacity={selected.size && !on && !hot ? 0.3 : 0.9}
                        stroke={on || hot ? "#22d3ee" : "none"} strokeWidth={1.5} className="cursor-pointer"
                        onMouseEnter={() => setHover(i.toi_id)} onMouseLeave={() => setHover(null)} onClick={e => toggle(i.toi_id, e)}>
                        <title>{`${i.pl_name}  ${i.radius?.toFixed(2)} R⊕  ${i.period?.toFixed(2)} d`}</title>
                      </circle>
                    );
                  })}
                </svg>
              </div>

              <div className="surface-card p-3">
                <div className="mb-2 flex items-center justify-between">
                  <h3 className="panel-title">Selected ({picked.length})</h3>
                  <div className="flex gap-3 text-2xs">
                    <button disabled={!picked.length} onClick={() => download(picked, "eefn_selected.csv")} className="cursor-pointer text-accent hover:underline disabled:opacity-40">export selected</button>
                    <button onClick={() => download(shown, "eefn_shown.csv")} className="cursor-pointer text-accent hover:underline">export shown</button>
                  </div>
                </div>
                <div className="max-h-[320px] overflow-auto">
                  <table className="w-full text-left font-mono text-[10px]">
                    <thead className="sticky top-0 bg-surface-2 text-muted">
                      <tr><th className="px-1 py-1">TOI</th><th className="px-1">RA</th><th className="px-1">Dec</th><th className="px-1">R⊕</th><th className="px-1">P (d)</th><th className="px-1">Flags</th></tr>
                    </thead>
                    <tbody>
                      {picked.slice(0, 200).map(i => (
                        <tr key={i.toi_id} className={`border-t border-border ${hover === i.toi_id ? "bg-accent/10" : ""}`}
                          onMouseEnter={() => setHover(i.toi_id)} onMouseLeave={() => setHover(null)}>
                          <td className="px-1 py-1"><Link href={`/candidates/${i.toi_id}`} className="text-ink hover:text-accent">{i.pl_name}</Link></td>
                          <td className="px-1">{i.ra?.toFixed(3) ?? "—"}</td><td className="px-1">{i.dec?.toFixed(3) ?? "—"}</td>
                          <td className="px-1">{i.radius?.toFixed(2) ?? "—"}</td><td className="px-1">{i.period?.toFixed(3) ?? "—"}</td>
                          <td className="px-1">{i.checks_flagged == null ? "n/a" : `${i.checks_flagged}/${i.checks_checkable}`}</td>
                        </tr>
                      ))}
                      {picked.length === 0 && <tr><td colSpan={6} className="px-1 py-4 text-center text-muted">Click cells or plot points to select.</td></tr>}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </div>
          <p className="mt-4 max-w-3xl text-[10px] leading-relaxed text-muted">
            Images are colour JPEG cutouts for locating a target and its neighbours, not calibrated data: they cannot be used for
            photometry. The surveys are years old (&quot;latest&quot; means the newest survey that covers the position). Credits: DESI Legacy Surveys,
            SkyMapper, DECaPS, Pan-STARRS1, DSS2 via CDS hips2fits (see the README).
          </p>
        </>
      )}
    </div>
  );
}
