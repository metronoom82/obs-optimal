import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import { Cpu, HardDrive, Monitor, Activity, RefreshCw, ArrowRight, AlertTriangle, CheckCircle2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useApp } from '@/hooks/useApp';
import type { SystemScan } from '@/types';

export default function Scan() {
  const navigate = useNavigate();
  const { scanResult, setScanResult, setSettings, setConfigResult } = useApp();
  const [isScanning, setIsScanning] = useState<boolean>(() => scanResult === null);
  const [error, setError] = useState<string | null>(null);

  const runScan = useCallback(async () => {
    setIsScanning(true);
    setError(null);
    try {
      const resp = await fetch('/api/scan', { headers: { Accept: 'application/json' } });
      if (!resp.ok) {
        let detail = `Server gaf HTTP ${resp.status}`;
        try {
          const body = (await resp.json()) as { detail?: string };
          if (body.detail) detail = body.detail;
        } catch {
          // Negeer JSON-parse fout op foutpagina
        }
        throw new Error(detail);
      }
      const data = (await resp.json()) as SystemScan;
      setScanResult(data);
      setSettings(null);
      setConfigResult(null);
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      setError(
        `Kon geen systeemscan uitvoeren via /api/scan: ${msg}. Controleer of het dashboard via START.bat (of python -m obs_4k_optimizer --serve) is gestart.`,
      );
    } finally {
      setIsScanning(false);
    }
  }, [setScanResult, setSettings, setConfigResult]);

  useEffect(() => {
    if (scanResult !== null) return;
    const t = window.setTimeout(() => {
      void runScan();
    }, 0);
    return () => window.clearTimeout(t);
  }, [scanResult, runScan]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight">Stap 1 — Systeemscan</h2>
          <p className="text-sm text-muted-foreground mt-1">
            Uitgelezen van deze computer via de backend (<code className="text-foreground">/api/scan</code>). Er worden geen zware benchmarkprogramma&apos;s gestart.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" onClick={() => void runScan()} disabled={isScanning}>
            <RefreshCw className={`w-4 h-4 mr-2 ${isScanning ? 'animate-spin' : ''}`} />
            {isScanning ? 'Bezig met scannen...' : 'Opnieuw scannen'}
          </Button>
          <Button
            onClick={() => navigate('/optimize')}
            disabled={!scanResult}
            className="gradient-primary text-primary-foreground font-semibold"
          >
            Naar Optimalisatie <ArrowRight className="w-4 h-4 ml-2" />
          </Button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-destructive/50 bg-destructive/10 p-4 flex items-start gap-3">
          <AlertTriangle className="w-5 h-5 text-destructive flex-shrink-0 mt-0.5" />
          <div className="space-y-1">
            <p className="text-sm font-semibold text-destructive">Systeemscan mislukt</p>
            <p className="text-xs text-foreground/90 leading-relaxed">{error}</p>
          </div>
        </div>
      )}

      {isScanning && !scanResult && (
        <div className="card-glass rounded-2xl p-10 flex flex-col items-center justify-center text-center">
          <div className="w-10 h-10 border-2 border-primary border-t-transparent rounded-full animate-spin mb-4" />
          <p className="font-medium">Bezig met uitlezen van CPU, GPU, RAM en OBS-installatie...</p>
          <p className="text-xs text-muted-foreground mt-2">Dit duurt meestal enkele seconden (op Windows kan WMI iets langer doen).</p>
        </div>
      )}

      {scanResult && (
        <div className="space-y-5">
          <div className="card-glass rounded-2xl p-5 flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <div className="w-11 h-11 rounded-xl bg-primary/10 flex items-center justify-center text-primary">
                <Activity className="w-5 h-5" />
              </div>
              <div>
                <p className="text-xs text-muted-foreground">Automatisch geadviseerd hardware-profiel</p>
                <p className="text-lg font-bold text-primary uppercase">{scanResult.profile}</p>
              </div>
            </div>
            <div className="text-right text-xs text-muted-foreground">
              <p>
                {scanResult.os?.name} {scanResult.os?.version ? `· ${String(scanResult.os.version).slice(0, 24)}` : ''}
              </p>
              <p className="mt-1">Encoders gedetecteerd: {(scanResult.encoders || []).length}</p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* CPU */}
            <div className="card-glass rounded-xl p-5">
              <div className="flex items-center gap-2.5 mb-3">
                <Cpu className="w-5 h-5 text-primary" />
                <h3 className="font-semibold">Processor (CPU)</h3>
              </div>
              <p className="text-sm font-medium leading-snug mb-2 break-words">{scanResult.cpu?.name ?? 'Onbekend'}</p>
              <div className="text-xs text-muted-foreground space-y-1">
                <p>
                  Kernen / threads: {scanResult.cpu?.physical_cores ?? '?'} fysiek / {scanResult.cpu?.logical_cores ?? '?'} logisch
                </p>
                {scanResult.cpu?.max_frequency_mhz ? (
                  <p>Max kloksnelheid: {(scanResult.cpu.max_frequency_mhz / 1000).toFixed(2)} GHz</p>
                ) : null}
                <p>Architectuur: {scanResult.cpu?.architecture || '-'}</p>
              </div>
            </div>

            {/* RAM */}
            <div className="card-glass rounded-xl p-5">
              <div className="flex items-center gap-2.5 mb-3">
                <HardDrive className="w-5 h-5 text-primary" />
                <h3 className="font-semibold">Werkgeheugen (RAM)</h3>
              </div>
              <p className="text-2xl font-bold mb-2">{scanResult.ram?.total_gb ?? 0} GB</p>
              <div className="text-xs text-muted-foreground space-y-1">
                <p>Beschikbaar nu: {scanResult.ram?.available_gb ?? 0} GB</p>
                <p>In gebruik: {scanResult.ram?.used_percent ?? 0}%</p>
              </div>
            </div>

            {/* GPU */}
            <div className="card-glass rounded-xl p-5 md:col-span-2">
              <div className="flex items-center gap-2.5 mb-3">
                <Monitor className="w-5 h-5 text-primary" />
                <h3 className="font-semibold">Grafische kaart (GPU)</h3>
              </div>
              {scanResult.gpus && scanResult.gpus.length > 0 ? (
                <div className="space-y-3">
                  {scanResult.gpus.map((g, idx) => (
                    <div key={`${g.name}-${idx}`} className="rounded-lg bg-muted/30 border border-border/60 p-3.5">
                      <p className="font-medium text-sm">{g.name}</p>
                      <p className="text-xs text-muted-foreground mt-1">
                        Fabrikant: {g.vendor || 'Onbekend'}
                        {g.vram_mb ? ` · VRAM: ${(g.vram_mb / 1024).toFixed(1)} GB` : ' · VRAM niet gemeld'}
                        {g.driver_version && g.driver_version !== 'Onbekend' ? ` · Driver: ${g.driver_version}` : ''}
                      </p>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-muted-foreground leading-relaxed">
                  Geen specifieke GPU gedetecteerd door de beschikbare detectiemethoden (WMI / GPUtil / systeeminfo).
                  Als er wel een GPU aanwezig is maar niet wordt weergegeven, kun je in Optimalisatie het profiel handmatig kiezen.
                  Anders zal de optimalisatie CPU-encoding (x264) adviseren.
                </p>
              )}
            </div>
          </div>

          {/* Encoders en codecs */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="card-glass rounded-xl p-5">
              <h3 className="font-semibold mb-3">Beschikbare encoders voor deze hardware</h3>
              <div className="flex flex-wrap gap-2">
                {(scanResult.encoders || []).length > 0 ? (
                  (scanResult.encoders || []).map((enc) => (
                    <span
                      key={enc}
                      className="px-2.5 py-1 rounded-md bg-primary/10 text-primary text-xs font-mono border border-primary/20"
                    >
                      {enc}
                    </span>
                  ))
                ) : (
                  <span className="text-xs text-muted-foreground">Geen encoders gerapporteerd (valt terug op x264).</span>
                )}
              </div>
              {scanResult.codecs && (
                <div className="mt-4 text-xs text-muted-foreground space-y-1">
                  <p>H.264: {scanResult.codecs.h264?.encode ? 'Hardware/CPU encoding beschikbaar' : 'Niet beschikbaar'}</p>
                  <p>HEVC (H.265): {scanResult.codecs.hevc?.encode ? 'Encoding beschikbaar' : 'Niet beschikbaar'}</p>
                  <p>AV1 (hardware): {scanResult.codecs.av1?.encode ? 'Encoding beschikbaar' : 'Niet aanwezig'}</p>
                </div>
              )}
            </div>

            <div className="card-glass rounded-xl p-5 space-y-3">
              <h3 className="font-semibold">OBS Studio status</h3>
              {scanResult.obs_installation ? (
                <div className="flex items-start gap-2 text-xs">
                  <CheckCircle2 className="w-4 h-4 text-emerald-400 flex-shrink-0 mt-0.5" />
                  <div>
                    <p className="font-medium text-foreground">OBS-installatie gevonden</p>
                    <p className="text-muted-foreground break-all mt-0.5">{scanResult.obs_installation}</p>
                  </div>
                </div>
              ) : (
                <div className="flex items-start gap-2 text-xs">
                  <AlertTriangle className="w-4 h-4 text-amber-400 flex-shrink-0 mt-0.5" />
                  <div>
                    <p className="font-medium text-foreground">OBS-installatiemap niet in standaardlocaties gevonden</p>
                    <p className="text-muted-foreground mt-0.5">
                      Je kunt wel een profiel berekenen. Voor toepassen moet OBS Studio eenmalig opgestart zijn zodat de configuratiemap bestaat.
                    </p>
                  </div>
                </div>
              )}

              <div className="text-xs space-y-1 text-muted-foreground pt-2 border-t border-border/60">
                <p>
                  OBS-configuratiemap: <span className="text-foreground">{scanResult.obs_config_dir || '-'}</span>{' '}
                  {scanResult.obs_config_found !== undefined
                    ? scanResult.obs_config_found
                      ? '(gevonden)'
                      : '(nog niet aanwezig)'
                    : ''}
                </p>
                <p>
                  Profielen in OBS:{' '}
                  <span className="text-foreground">
                    {scanResult.obs_profiles && scanResult.obs_profiles.length > 0
                      ? scanResult.obs_profiles.join(', ')
                      : 'Geen opgeslagen profielen gevonden'}
                  </span>
                </p>
                <p>
                  Scene-collecties in OBS:{' '}
                  <span className="text-foreground">
                    {scanResult.obs_scenes && scanResult.obs_scenes.length > 0
                      ? scanResult.obs_scenes.join(', ')
                      : 'Geen scene-collecties gevonden'}
                  </span>
                </p>
                <p className={scanResult.obs_running ? 'text-amber-400 font-medium' : 'text-emerald-400'}>
                  OBS proces: {scanResult.obs_running ? 'Draait nu (sluit af voor toepassen!)' : 'Niet actief'}
                </p>
              </div>
            </div>
          </div>

          {scanResult.warnings && scanResult.warnings.length > 0 && (
            <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 space-y-1.5">
              <p className="text-xs font-semibold text-amber-300">Let op bij deze scan:</p>
              {scanResult.warnings.map((w, i) => (
                <p key={i} className="text-xs text-amber-100/90">• {w}</p>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
