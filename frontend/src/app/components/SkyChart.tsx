"use client";

import { useEffect, useMemo, useState } from "react";
import { Compass } from "lucide-react";
import { apiUrl } from "@/lib/api";

interface GaiaSource {
  source_id: string;
  ra: number;
  dec: number;
  g: number | null;
  sep_arcsec: number;
  is_target: boolean;
}

interface SurveyInfo {
  label: string;
  short: string;
  available: boolean;
  url?: string | null;
  reason?: string | null;
}

interface SkyInfo {
  tic_id: number;
  ra: number;
  dec: number;
  fov_arcmin: number;
  image_px: number;
  scale_arcsec_per_px: number;
  tess_pixel_arcsec: number;
  latest: string | null;
  surveys: Record<string, SurveyInfo>;
  gaia: { sources: GaiaSource[]; n_sources: number; target_source_id: string | null; epoch: string } | null;
  notes: string[];
}

const PX = 400;

export default function SkyChart({ toiId, label }: { toiId: number; label?: string }) {
  const [info, setInfo] = useState<SkyInfo | null>(null);
  const [survey, setSurvey] = useState<string>("");
  const [maxG, setMaxG] = useState(18);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = () =>
    fetch(apiUrl(`/api/v1/candidates/${toiId}/sky`))
      .then(r => (r.ok ? r.json() : Promise.reject(new Error(`Backend returned ${r.status}`))))
      .then((d: SkyInfo) => {
        setInfo(d);
        // default to the newest image; keep the user's own choice if it is still available
        if (d.latest) setSurvey(s => (s && d.surveys[s]?.available ? s : (d.latest as string)));
      })
      .catch(e => setError(e instanceof Error ? e.message : "Could not load sky data"));

  useEffect(() => { load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [toiId]);

  const download = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await fetch(apiUrl(`/api/v1/candidates/${toiId}/sky/fetch`), { method: "POST" });
      if (!r.ok) throw new Error(`Download failed (${r.status})`);
      const d = await r.json();
      setInfo(d.sky);
      if (d.sky.latest) setSurvey(d.sky.latest);
      if (d.fetch?.errors?.length) setError(`Some parts failed: ${d.fetch.errors.join(", ")}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Download failed");
    } finally {
      setBusy(false);
    }
  };

  const scale = info?.scale_arcsec_per_px ?? 0.75;
  const target = info?.gaia?.sources.find(s => s.is_target) ?? null;
  const targetG = target?.g ?? null;

  const markers = useMemo(() => {
    if (!info?.gaia) return [];
    const cosd = Math.cos((info.dec * Math.PI) / 180);
    return info.gaia.sources
      .filter(s => s.g != null && s.g <= maxG)
      .map(s => {
        const x = PX / 2 - ((s.ra - info.ra) * cosd * 3600) / scale; // east is left
        const y = PX / 2 - ((s.dec - info.dec) * 3600) / scale;
        const r = Math.min(12, Math.max(2, 3 + (19 - (s.g as number)) * 0.9));
        return { ...s, x, y, r, dG: targetG != null ? (s.g as number) - targetG : null };
      })
      .filter(m => m.x > -10 && m.x < PX + 10 && m.y > -10 && m.y < PX + 10);
  }, [info, maxG, scale, targetG]);

  // Neighbours near enough, and not much fainter, to matter inside a TESS photometric aperture.
  const close = useMemo(
    () => markers.filter(m => !m.is_target && m.sep_arcsec <= 2 * (info?.tess_pixel_arcsec ?? 21) && m.dG != null && m.dG <= 4)
      .sort((a, b) => a.sep_arcsec - b.sep_arcsec).slice(0, 8),
    [markers, info],
  );

  const current = info?.surveys[survey];
  const pixBox = (info?.tess_pixel_arcsec ?? 21) / scale;

  return (
    <div className="surface-card p-5 flex flex-col gap-3">
      <h3 className="panel-title">
        <Compass className="h-4.5 w-4.5 text-accent" /> Sky view and nearby stars
      </h3>
      {info?.latest && <p className="text-[11px] text-muted">Latest image: {info.surveys[info.latest]?.label}</p>}

      {!info && !error && <p className="text-xs text-muted">Loading sky data...</p>}
      {error && <p className="text-xs text-severity-high">{error}</p>}

      {info && (
        <>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            {Object.entries(info.surveys).filter(([, s]) => s.available).map(([k, s]) => (
              <button
                key={k}
                disabled={!s.available}
                onClick={() => setSurvey(k)}
                title={s.label}
                className={`rounded-md border px-2.5 py-1 cursor-pointer disabled:cursor-not-allowed disabled:opacity-40 ${
                  survey === k && s.available ? "border-accent/40 bg-accent/10 text-accent" : "border-border bg-surface-2 text-ink"
                }`}
              >
                {s.short}{k === info.latest ? " (latest)" : ""}
              </button>
            ))}
            <label className="ml-auto flex items-center gap-2 text-muted">
              Stars to G ≤ {maxG}
              <input type="range" min={14} max={19} value={maxG} onChange={e => setMaxG(Number(e.target.value))} />
            </label>
          </div>

          {current?.available && current.url ? (
            <div className="relative mx-auto w-full max-w-[420px] overflow-hidden rounded-lg border border-border bg-black">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={apiUrl(current.url)} alt={`Sky cutout around TIC ${info.tic_id}`} className="block w-full" />
              <svg viewBox={`0 0 ${PX} ${PX}`} className="absolute inset-0 h-full w-full" aria-label="Gaia sources and TESS pixel overlay">
                {markers.map(m => (
                  <circle
                    key={m.source_id}
                    cx={m.x} cy={m.y} r={m.r}
                    fill="none"
                    stroke={m.is_target ? "#22d3ee" : "#fbbf24"}
                    strokeWidth={m.is_target ? 2 : 1}
                    opacity={m.is_target ? 1 : 0.8}
                  >
                    <title>{`Gaia DR3 ${m.source_id}  G=${(m.g as number).toFixed(2)}${m.dG != null ? `  dG=${m.dG >= 0 ? "+" : ""}${m.dG.toFixed(1)}` : ""}  ${m.sep_arcsec.toFixed(1)}"`}</title>
                  </circle>
                ))}
                {/* Target highlight: drawn at the field centre from the host coordinates, so it shows even
                    when no Gaia source was matched. */}
                <g>
                  <circle cx={PX / 2} cy={PX / 2} r={20} fill="none" stroke="#000000" strokeWidth={5} opacity={0.55} />
                  <circle cx={PX / 2} cy={PX / 2} r={20} fill="none" stroke="#22d3ee" strokeWidth={2.5} />
                  {[[0, -1], [0, 1], [-1, 0], [1, 0]].map(([dx, dy], i) => (
                    <line key={i} x1={PX / 2 + dx * 26} y1={PX / 2 + dy * 26} x2={PX / 2 + dx * 40} y2={PX / 2 + dy * 40}
                      stroke="#22d3ee" strokeWidth={2.5} />
                  ))}
                  {label && (
                    <text x={PX / 2} y={PX / 2 - 48} fill="#22d3ee" fontSize={13} fontWeight={700} textAnchor="middle"
                      stroke="#000000" strokeWidth={3} paintOrder="stroke">{label}</text>
                  )}
                </g>
                <rect
                  x={PX / 2 - pixBox / 2} y={PX / 2 - pixBox / 2} width={pixBox} height={pixBox}
                  fill="none" stroke="#ffffff" strokeWidth={1.5} strokeDasharray="4 3"
                />
                <line x1={8} y1={PX - 10} x2={8 + 60 / scale} y2={PX - 10} stroke="#ffffff" strokeWidth={2} />
                <text x={8} y={PX - 15} fill="#ffffff" fontSize={11}>60&quot;</text>
                <text x={PX - 8} y={14} fill="#ffffff" fontSize={11} textAnchor="end">N↑ E←</text>
              </svg>
            </div>
          ) : (
            <div className="rounded-lg border border-border bg-surface-2 p-4 text-xs text-muted">
              {current?.reason ?? "No image available."}
              {Object.values(info.surveys).some(s => s.reason === "not downloaded yet") && (
                <div className="mt-2">
                  <button
                    onClick={download}
                    disabled={busy}
                    className="rounded-md border border-accent/30 bg-accent/10 px-3 py-1.5 text-accent cursor-pointer disabled:opacity-50"
                  >
                    {busy ? "Downloading (10-20 s)..." : "Download images for this target"}
                  </button>
                </div>
              )}
            </div>
          )}

          <p className="text-[10px] leading-relaxed text-muted">
            Cyan ring and ticks: the target. Amber: other Gaia DR3 stars (circle size follows brightness). Dashed square: one 21&quot;
            TESS pixel; the real photometric aperture differs for every target and sector. Gaia positions are epoch
            J2016.0 while the images are older, so a star with a large proper motion appears displaced.
            {info.gaia ? ` ${info.gaia.n_sources} Gaia sources within 150" brighter than G=19.` : " Gaia neighbours not downloaded yet."}
          </p>

          {close.length > 0 && (
            <div className="font-mono text-xs">
              <div className="mb-1 text-muted">Nearby stars within two TESS pixels, at most 4 mag fainter:</div>
              {close.map(m => (
                <div key={m.source_id} className="flex justify-between border-b border-border py-1">
                  <span className="text-ink">Gaia DR3 {m.source_id.slice(-8)}</span>
                  <span className="text-muted">G {(m.g as number).toFixed(1)} · dG {m.dG! >= 0 ? "+" : ""}{m.dG!.toFixed(1)} · {m.sep_arcsec.toFixed(1)}&quot;</span>
                </div>
              ))}
            </div>
          )}
          {info.gaia && target == null && (
            <p className="text-[10px] text-severity-high">No Gaia source within 3&quot; of the target position, so magnitude differences are not shown.</p>
          )}
          <p className="text-[10px] text-muted">
            Images via CDS hips2fits: DESI Legacy Surveys, SkyMapper, DECaPS, Pan-STARRS1, DSS2 (credits in the README). Gaia DR3 (ESA/Gaia/DPAC).
          </p>
        </>
      )}
    </div>
  );
}
