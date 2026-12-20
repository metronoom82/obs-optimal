import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import { Zap, ArrowRight, ArrowLeft, RefreshCw, AlertTriangle, Info } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useApp } from '@/hooks/useApp';
import type { OptimizedSettings, SystemScan } from '@/types';

interface FormPrefs {
  profile: string;      // 'auto' of een van ultra/high/medium/low/igpu/software
  resolution: string;   // 'auto' of bv. '3840x2160'
  fps: string;          // 'auto' of '60' / '30'
  format: string;       // 'mkv', 'mp4', 'hybrid_mp4', 'fragmented_mp4'
}

function buildPreferencesPayload(form: FormPrefs): Record<string, unknown> {
  const prefs: Record<string, unknown> = {};
  if (form.profile !== 'auto') prefs.profile = form.profile;
  if (form.resolution !== 'auto') prefs.target_resolution = form.resolution;
  if (form.fps !== 'auto') prefs.target_fps = parseInt(form.fps, 10);
  if (form.format) prefs.record_format = form.format;
  return prefs;
}

export default function Optimize() {
  const navigate = useNavigate();
  const { scanResult, setScanResult, settings, setSettings } = useApp();
  const [form, setForm] = useState<FormPrefs>({
    profile: 'auto',
    resolution: 'auto',
    fps: 'auto',
    format: settings?.output?.format ?? 'mkv',
  });
  const [isBusy, setIsBusy] = useState<boolean>(() => settings === null);
  const [error, setError] = useState<string | null>(null);

  const calculate = useCallback(
    async (currentScan: SystemScan | null) => {
      setError(null);
      try {
        let scan = currentScan;
        if (!scan) {
          const scanResp = await fetch('/api/scan', { headers: { Accept: 'application/json' } });
          if (!scanResp.ok) throw new Error(`Systeemscan mislukt (HTTP ${scanResp.status}).`);
          scan = (await scanResp.json()) as SystemScan;
          setScanResult(scan);
        }

        const resp = await fetch('/api/optimize', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
          body: JSON.stringify({
            scan_result: scan,
            preferences: buildPreferencesPayload(form),
          }),
        });
        if (!resp.ok) {
          let msg = `Optimalisatie mislukt (HTTP ${resp.status}).`;
          try {
            const b = (await resp.json()) as { detail?: string };
            if (b.detail) msg = b.detail;
          } catch {
            // negeer parse fout
          }
          throw new Error(msg);
        }
        const data = (await resp.json()) as OptimizedSettings;
        setSettings(data);
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      } finally {
        setIsBusy(false);
      }
    },
    [form, setScanResult, setSettings],
  );

  useEffect(() => {
    if (settings !== null) return;
    const t = window.setTimeout(() => {
      setIsBusy(true);
      void calculate(scanResult);
    }, 0);
    return () => window.clearTimeout(t);
    // Alleen bij het eerste openen automatisch berekenen wanneer er nog geen instellingen in de sessie zitten.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const qualityLabel = (s: OptimizedSettings): { label: string; value: string } => {
    const rc = (s.output.rate_control || '').toUpperCase();
    if (rc === 'CQP') return { label: 'CQP (lager = hogere kwaliteit)', value: String(s.output.cqp ?? '-') };
    if (rc === 'CRF') return { label: 'CRF (lager = hogere kwaliteit)', value: String(s.output.crf ?? '-') };
    if (rc === 'ICQ') return { label: 'ICQ (lager = hogere kwaliteit)', value: String(s.output.icq_quality ?? '-') };
    return { label: 'Bitrate', value: s.output.bitrate ? `${s.output.bitrate} kbps` : '-' };
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight">Stap 2 — Optimalisatie</h2>
          <p className="text-sm text-muted-foreground mt-1">
            Instellingen berekend voor jouw hardware via <code className="text-foreground">/api/optimize</code>. Nog niets is naar OBS geschreven.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" onClick={() => navigate('/scan')}>
            <ArrowLeft className="w-4 h-4 mr-2" /> Terug naar Scan
          </Button>
          <Button onClick={() => navigate('/configure')} disabled={!settings || isBusy} className="gradient-primary text-primary-foreground font-semibold">
            Naar Configureren <ArrowRight className="w-4 h-4 ml-2" />
          </Button>
        </div>
      </div>

      {/* Keuzepaneel */}
      <div className="card-glass rounded-2xl p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold flex items-center gap-2">
            <Zap className="w-4 h-4 text-primary" /> Voorkeuren (optioneel aan te passen)
          </h3>
          {scanResult && (
            <span className="text-xs text-muted-foreground">
              Scan-basis: <strong className="text-primary uppercase">{scanResult.profile}</strong>
            </span>
          )}
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 text-xs">
          <label className="space-y-1.5 block">
            <span className="text-muted-foreground font-medium">Profiel niveau</span>
            <select
              value={form.profile}
              onChange={(e) => setForm({ ...form, profile: e.target.value })}
              className="w-full rounded-lg bg-background border border-border px-3 py-2 text-foreground focus:outline-none focus:border-primary"
            >
              <option value="auto">Automatisch uit scan</option>
              <option value="ultra">Ultra</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
              <option value="igpu">iGPU</option>
              <option value="software">Software (x264)</option>
            </select>
          </label>
          <label className="space-y-1.5 block">
            <span className="text-muted-foreground font-medium">Opname-resolutie</span>
            <select
              value={form.resolution}
              onChange={(e) => setForm({ ...form, resolution: e.target.value })}
              className="w-full rounded-lg bg-background border border-border px-3 py-2 text-foreground focus:outline-none focus:border-primary"
            >
              <option value="auto">Volgens profiel</option>
              <option value="3840x2160">3840 × 2160 (4K UHD)</option>
              <option value="2560x1440">2560 × 1440 (QHD)</option>
              <option value="1920x1080">1920 × 1080 (Full HD)</option>
            </select>
          </label>
          <label className="space-y-1.5 block">
            <span className="text-muted-foreground font-medium">Frames per seconde</span>
            <select
              value={form.fps}
              onChange={(e) => setForm({ ...form, fps: e.target.value })}
              className="w-full rounded-lg bg-background border border-border px-3 py-2 text-foreground focus:outline-none focus:border-primary"
            >
              <option value="auto">Volgens profiel</option>
              <option value="60">60 FPS</option>
              <option value="30">30 FPS</option>
            </select>
          </label>
          <label className="space-y-1.5 block">
            <span className="text-muted-foreground font-medium">Container (RecFormat2)</span>
            <select
              value={form.format}
              onChange={(e) => setForm({ ...form, format: e.target.value })}
              className="w-full rounded-lg bg-background border border-border px-3 py-2 text-foreground focus:outline-none focus:border-primary"
            >
              <option value="mkv">MKV — aanbevolen (multi-spoor &amp; crashbestendig)</option>
              <option value="mp4">MP4 (handig voor editors, wel eerst testen!)</option>
              <option value="hybrid_mp4">Hybrid MP4</option>
              <option value="fragmented_mp4">Fragmented MP4</option>
            </select>
          </label>
        </div>
        <div className="flex items-center gap-3">
          <Button
            onClick={() => {
              setIsBusy(true);
              void calculate(scanResult);
            }}
            disabled={isBusy}
            size="sm"
            variant="secondary"
          >
            <RefreshCw className={`w-3.5 h-3.5 mr-2 ${isBusy ? 'animate-spin' : ''}`} />
            Herbereken met deze keuze
          </Button>
          <span className="text-[11px] text-muted-foreground">
            Tip: OBS Audio-instellingen pas je later (of eerst op het tabblad Audio Setup) aan.
          </span>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-destructive/50 bg-destructive/10 p-4 flex items-start gap-3">
          <AlertTriangle className="w-5 h-5 text-destructive flex-shrink-0 mt-0.5" />
          <div>
            <p className="text-sm font-semibold text-destructive">Kon instellingen niet berekenen</p>
            <p className="text-xs text-foreground/90 mt-1">{error}</p>
          </div>
        </div>
      )}

      {isBusy && !settings && (
        <div className="card-glass rounded-2xl p-10 text-center">
          <div className="w-10 h-10 border-2 border-primary border-t-transparent rounded-full animate-spin mx-auto mb-4" />
          <p className="text-sm text-muted-foreground">Optimalisatie wordt berekend door de server...</p>
        </div>
      )}

      {settings && (
        <div className="space-y-5">
          <div className="card-glass rounded-2xl p-6">
            <div className="flex flex-wrap items-center justify-between gap-3 mb-6 pb-4 border-b border-border">
              <div>
                <h3 className="text-lg font-bold text-gradient">{settings.profile_label || settings.description || settings.profile}</h3>
                <p className="text-xs text-muted-foreground mt-1">
                  Geschatte bestandsgrootte: ongeveer <strong className="text-foreground">{settings.estimated_size_gb_per_hour}</strong> GB per uur opname
                </p>
              </div>
              <span className="text-xs font-mono px-3 py-1 rounded-lg bg-primary/10 text-primary border border-primary/20">
                {settings.profile.toUpperCase()}
              </span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-5 text-xs">
              {/* Video */}
              <div className="rounded-xl bg-muted/20 border border-border/60 p-4 space-y-2.5">
                <h4 className="font-semibold text-sm text-foreground">Video (basic.ini [Video])</h4>
                <div className="flex justify-between"><span className="text-muted-foreground">Basis (canvas)</span><span className="font-mono">{settings.video.base_res}</span></div>
                <div className="flex justify-between"><span className="text-muted-foreground">Uitvoer</span><span className="font-mono font-semibold">{settings.video.output_res}</span></div>
                <div className="flex justify-between"><span className="text-muted-foreground">FPS</span><span className="font-mono">{settings.video.fps}</span></div>
                <div className="flex justify-between"><span className="text-muted-foreground">Filter</span><span className="font-mono">{settings.video.downscale_filter}</span></div>
              </div>

              {/* Encoder */}
              <div className="rounded-xl bg-muted/20 border border-border/60 p-4 space-y-2.5">
                <h4 className="font-semibold text-sm text-foreground">Encoder (recordEncoder.json)</h4>
                <div className="flex justify-between gap-2"><span className="text-muted-foreground">OBS ID</span><span className="font-mono break-all text-right">{settings.output.obs_encoder}</span></div>
                <div className="flex justify-between"><span className="text-muted-foreground">Rate control</span><span className="font-mono">{settings.output.rate_control}</span></div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">{qualityLabel(settings).label}</span>
                  <span className="font-mono font-semibold">{qualityLabel(settings).value}</span>
                </div>
                {settings.output.preset ? (
                  <div className="flex justify-between"><span className="text-muted-foreground">Preset</span><span className="font-mono">{settings.output.preset}</span></div>
                ) : (
                  <div className="flex justify-between"><span className="text-muted-foreground">Preset</span><span className="text-muted-foreground">n.v.t. (target_usage in QSV)</span></div>
                )}
                {settings.output.profile && (
                  <div className="flex justify-between"><span className="text-muted-foreground">Codec-profiel</span><span className="font-mono">{settings.output.profile}</span></div>
                )}
                <div className="flex justify-between"><span className="text-muted-foreground">Keyframes</span><span className="font-mono">{settings.output.keyint_sec} s</span></div>
              </div>

              {/* Audio */}
              <div className="rounded-xl bg-muted/20 border border-border/60 p-4 space-y-2.5">
                <h4 className="font-semibold text-sm text-foreground">Audio (basic.ini &amp; scene-kopie)</h4>
                <div className="flex justify-between"><span className="text-muted-foreground">Sample rate</span><span className="font-mono">{settings.audio.sample_rate} Hz</span></div>
                <div className="flex justify-between"><span className="text-muted-foreground">Kanalen</span><span className="font-mono">{settings.audio.channels === 1 ? 'Mono' : 'Stereo'}</span></div>
                <div className="flex justify-between"><span className="text-muted-foreground">Opname-sporen</span><span className="font-mono font-semibold">{settings.audio.num_tracks} sporen (RecTracks={settings.audio.rec_tracks ?? (settings.audio.include_mix ? 7 : 3)})</span></div>
                <div className="flex justify-between"><span className="text-muted-foreground">Mix-spoor (3)</span><span className="font-mono">{settings.audio.include_mix ? 'Aan' : 'Uit'}</span></div>
                <p className="text-muted-foreground text-[11px] pt-1 leading-relaxed">
                  Sporen: {(settings.audio.track_names || []).slice(0, settings.audio.include_mix ? 3 : 2).join(' / ')}
                </p>
              </div>
            </div>

            {/* Samenvatting recordEncoder.json */}
            <div className="mt-5 rounded-lg bg-background/70 border border-border p-3.5">
              <p className="text-xs font-medium mb-2 flex items-center gap-2">
                <Info className="w-3.5 h-3.5 text-primary" />
                Wordt exact zo in <code className="text-primary">4K Optimizer/recordEncoder.json</code> gezet (en geactiveerd via RecEncoder in basic.ini):
              </p>
              <pre className="text-[11px] font-mono text-muted-foreground overflow-x-auto">
                {JSON.stringify(settings.output.encoder_settings || {}, null, 2)}
              </pre>
            </div>
          </div>

          {settings.warnings && settings.warnings.length > 0 && (
            <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 space-y-1.5">
              <p className="text-xs font-semibold text-amber-300">Opmerkingen bij deze optimalisatie:</p>
              {settings.warnings.map((w, i) => (
                <p key={i} className="text-xs text-amber-100/90">• {w}</p>
              ))}
            </div>
          )}

          <div className="flex justify-end">
            <Button onClick={() => navigate('/configure')} className="gradient-primary text-primary-foreground font-semibold">
              Klaar om te configureren <ArrowRight className="w-4 h-4 ml-2" />
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
