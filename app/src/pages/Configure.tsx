import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import { Settings, ShieldCheck, AlertTriangle, RotateCcw, ArrowRight, ArrowLeft, CheckCircle2, XCircle, Loader2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useApp } from '@/hooks/useApp';
import { syncAudioIntoSettings } from '@/lib/audioHelpers';
import type { BackupInfo, ConfigResult, OptimizedSettings, RollbackResult } from '@/types';

export default function Configure() {
  const navigate = useNavigate();
  const { settings, setSettings, audioPrefs, setAudioPrefs, configResult, setConfigResult, status, refreshStatus } = useApp();
  const [isApplying, setIsApplying] = useState(false);
  const [isRollingBack, setIsRollingBack] = useState(false);
  const [networkError, setNetworkError] = useState<string | null>(null);
  const [backups, setBackups] = useState<BackupInfo[]>([]);
  const [rollbackResult, setRollbackResult] = useState<RollbackResult | null>(null);

  const loadBackups = useCallback(async () => {
    try {
      const resp = await fetch('/api/backups', { headers: { Accept: 'application/json' } });
      if (resp.ok) {
        const list = (await resp.json()) as BackupInfo[];
        setBackups(list);
      }
    } catch {
      // stil blijven; hoofdflow wordt niet door backups-lijst geblokkeerd
    }
  }, []);

  useEffect(() => {
    const t = window.setTimeout(() => {
      void refreshStatus();
      void loadBackups();
    }, 0);
    return () => window.clearTimeout(t);
  }, [refreshStatus, loadBackups]);

  const applySettings = async () => {
    if (!settings) return;
    setIsApplying(true);
    setNetworkError(null);
    setRollbackResult(null);
    setConfigResult(null);
    try {
      // Haal de laatst opgeslagen audio-voorkeuren (Audio Setup pagina) op zodat die
      // ook meekomen als je daar pas later naar toe bent geweest.
      const synced = await syncAudioIntoSettings(settings, audioPrefs);
      setSettings(synced);
      setAudioPrefs({
        include_mix: synced.audio.include_mix,
        track_names: synced.audio.track_names,
        routing: synced.audio.routing ?? null,
        filters: synced.audio.filters ?? null,
        app_capture: synced.audio.app_capture ?? null,
      });

      const resp = await fetch('/api/apply', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify(synced as OptimizedSettings),
      });
      const data = (await resp.json()) as ConfigResult;
      if (!resp.ok) {
        throw new Error(`De server gaf een fout terug (HTTP ${resp.status}).`);
      }
      setConfigResult(data);
      await refreshStatus();
      void loadBackups();
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      setNetworkError(
        `Verbinding met de server mislukt tijdens toepassen: ${msg}. Er is mogelijk niets gewijzigd; controleer het servervenster.`,
      );
    } finally {
      setIsApplying(false);
    }
  };

  const rollback = async (backupId?: string) => {
    setIsRollingBack(true);
    setNetworkError(null);
    try {
      const body = backupId ? JSON.stringify({ backup_id: backupId }) : '{}';
      const resp = await fetch('/api/reset', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body,
      });
      const data = (await resp.json()) as RollbackResult;
      setRollbackResult(data);
      await refreshStatus();
      void loadBackups();
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      setNetworkError(`Verbinding mislukt bij terugzetten van back-up: ${msg}`);
    } finally {
      setIsRollingBack(false);
    }
  };

  const obsRunning = Boolean(status?.obs_running);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight">Stap 3 — Configuratie toepassen</h2>
          <p className="text-sm text-muted-foreground mt-1">
            Maakt een back-up en schrijft een apart profiel <strong className="text-foreground">4K Optimizer</strong> en kopie-scene-collectie <strong className="text-foreground">4K Optimizer.json</strong>.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" onClick={() => navigate('/optimize')}>
            <ArrowLeft className="w-4 h-4 mr-2" /> Terug naar Optimalisatie
          </Button>
          <Button variant="outline" onClick={() => navigate('/audio')}>
            Audio Setup bekijken
          </Button>
        </div>
      </div>

      {/* Live OBS-status waarschuwing */}
      {obsRunning && (
        <div className="rounded-xl border border-amber-500/50 bg-amber-500/10 p-4 flex items-start gap-3">
          <AlertTriangle className="w-5 h-5 text-amber-400 flex-shrink-0 mt-0.5" />
          <div className="space-y-1 text-xs">
            <p className="font-semibold text-amber-200 text-sm">OBS Studio is op dit moment actief — toepassen is geblokkeerd!</p>
            <p className="text-amber-100/90 leading-relaxed">
              Sluit OBS Studio volledig af via het OBS-menu (of de juiste sluitknop). Deze optimizer sluit OBS NOOIT zelf af
              en weigert netjes (`success=false`) elke poging om bestanden te wijzigen zolang OBS draait.
              Je originele profiel en scènes blijven zo gewoon ongemoeid.
            </p>
            <Button size="sm" variant="outline" className="mt-2" onClick={() => void refreshStatus()}>
              Status opnieuw controleren
            </Button>
          </div>
        </div>
      )}

      {networkError && (
        <div className="rounded-xl border border-destructive/50 bg-destructive/10 p-4 text-xs text-foreground space-y-1">
          <p className="font-semibold text-sm text-destructive">Fout bij communicatie met server</p>
          <p>{networkError}</p>
        </div>
      )}

      {/* Uitleg wat er gemaakt wordt */}
      <div className="card-glass rounded-2xl p-5 grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
        <div className="space-y-2">
          <p className="font-semibold text-sm text-foreground flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-400" /> Wat deze actie wel doet
          </p>
          <ul className="space-y-1.5 text-muted-foreground list-disc pl-4">
            <li>Maakt een manifest-back-up in <code className="text-foreground">%LOCALAPPDATA%\OBS4KOptimizer\backups\...</code>.</li>
            <li>Kopieert je huidige profiel naar <code className="text-foreground">basic/profiles/4K Optimizer</code> en past daar video, encoder en audio aan.</li>
            <li>Schrijft <code className="text-foreground">recordEncoder.json</code> in die 4K Optimizer profielmap (geen record.ini!).</li>
            <li>Kopieert je actieve scene-collectie naar <code className="text-foreground">basic/scenes/4K Optimizer.json</code> met audio <code className="text-foreground">mixers</code>.</li>
            <li>Stelt OBS zo in dat bij het starten het nieuwe profiel en de nieuwe scene-collectie actief zijn.</li>
          </ul>
        </div>
        <div className="space-y-2">
          <p className="font-semibold text-sm text-foreground">Wat ongemoeid blijft</p>
          <ul className="space-y-1.5 text-muted-foreground list-disc pl-4">
            <li>De <code className="text-foreground">basic.ini</code> en <code className="text-foreground">recordEncoder.json</code> van je originele profielen.</li>
            <li>De originele scene-collectie JSON-bestanden (<code className="text-foreground">Original.json</code> enz.).</li>
            <li>Het OBS-proces zelf (deze tool stopt of herstart OBS nooit).</li>
          </ul>
        </div>
      </div>

      {!settings ? (
        <div className="card-glass rounded-2xl p-8 text-center space-y-4">
          <p className="text-sm font-medium">Er zijn nog geen berekende instellingen beschikbaar voor deze stap.</p>
          <p className="text-xs text-muted-foreground">
            Voer eerst een systeemscan en optimalisatie uit, of ga naar het tabblad Optimalisatie om de instellingen te berekenen.
          </p>
          <div className="flex justify-center gap-3">
            <Button onClick={() => navigate('/scan')}>Start systeemscan</Button>
            <Button variant="outline" onClick={() => navigate('/optimize')}>Direct instellingen berekenen</Button>
          </div>
        </div>
      ) : (
        <div className="card-glass rounded-2xl p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h3 className="font-semibold text-base flex items-center gap-2">
                <Settings className="w-4 h-4 text-primary" /> Klaar om toe te passen
              </h3>
              <p className="text-xs text-muted-foreground mt-1">
                {settings.output.obs_encoder} · {settings.video.output_res} @ {settings.video.fps} FPS · {settings.output.format.toUpperCase()} · {settings.audio.num_tracks} audiosporen (RecTracks={settings.audio.rec_tracks ?? (settings.audio.include_mix ? 7 : 3)})
              </p>
            </div>
            <Button
              data-testid="apply-submit-button"
              onClick={() => void applySettings()}
              disabled={isApplying || isRollingBack || obsRunning}
              className="gradient-primary text-primary-foreground font-semibold glow-primary disabled:opacity-40 disabled:shadow-none disabled:saturate-0"
              size="lg"
            >
              {isApplying ? (
                <>
                  <Loader2 className="w-4 h-4 mr-2 animate-spin" /> Bezig met back-up maken en schrijven...
                </>
              ) : obsRunning ? (
                'Sluit OBS eerst af om toe te passen'
              ) : (
                'Back-up maken & Configuratie toepassen'
              )}
            </Button>
          </div>
          <p className="text-[11px] text-muted-foreground leading-relaxed">
            Door op deze knop te klikken gebeurt er ÉÉN echte actie naar de server (<code>/api/apply</code>) die direct je bestanden aanpast.
            Er wordt niets gesimuleerd: je ziet hieronder exact de stappen en meldingen die OBS-configuratiebestanden daadwerkelijk teruggeven.
          </p>
        </div>
      )}

      {/* Echte resultaten van /api/apply */}
      {configResult && (
        <div
          className={`rounded-2xl p-6 border space-y-4 ${
            configResult.success
              ? 'border-emerald-500/40 bg-emerald-500/5'
              : 'border-rose-500/40 bg-rose-500/5'
          }`}
        >
          <div className="flex items-center gap-3">
            {configResult.success ? (
              <CheckCircle2 className="w-6 h-6 text-emerald-400 flex-shrink-0" />
            ) : (
              <XCircle className="w-6 h-6 text-rose-400 flex-shrink-0" />
            )}
            <h3 className={`text-base font-bold ${configResult.success ? 'text-emerald-300' : 'text-rose-300'}`}>
              {configResult.success
                ? "Configuratie toegepast in profiel '4K Optimizer'!"
                : 'Configuratie is NIET toegepast (niets weggeschreven in originele profielen).'}
            </h3>
          </div>

          {configResult.steps && configResult.steps.length > 0 && (
            <ul className="space-y-2">
              {configResult.steps.map((st, idx) => (
                <li key={`${st.name}-${idx}`} className="flex items-start gap-2 text-xs">
                  {st.success ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-400 flex-shrink-0 mt-0.5" />
                  ) : (
                    <XCircle className="w-4 h-4 text-rose-400 flex-shrink-0 mt-0.5" />
                  )}
                  <div>
                    <span className="font-semibold text-foreground">{st.name}:</span>{' '}
                    <span className="text-muted-foreground">{st.message}</span>
                  </div>
                </li>
              ))}
            </ul>
          )}

          {configResult.errors && configResult.errors.length > 0 && (
            <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3.5 space-y-1.5">
              <p className="text-xs font-semibold text-rose-300">Foutmeldingen van de server:</p>
              {configResult.errors.map((err, i) => (
                <p key={i} className="text-xs text-rose-100 leading-relaxed">• {err}</p>
              ))}
            </div>
          )}

          {configResult.warnings && configResult.warnings.length > 0 && (
            <div className="space-y-1">
              {configResult.warnings.map((w, i) => (
                <p key={i} className="text-xs text-amber-200">Opmerking: {w}</p>
              ))}
            </div>
          )}

          {configResult.success && (
            <div className="rounded-lg bg-background/70 border border-border p-4 text-xs space-y-1.5">
              <p className="font-semibold text-foreground">Volgende stap in OBS:</p>
              <p className="text-muted-foreground">1. Start OBS Studio op. Rechtsonder staan Profiel en Scene Collectie al op <span className="text-foreground">4K Optimizer</span>.</p>
              <p className="text-muted-foreground">2. Maak een opname van 15 seconden om te controleren of beeld, microfoon en geluid kloppen.</p>
              {configResult.backup_dir && (
                <p className="text-muted-foreground pt-1 break-all">
                  Je back-up staat in: <code className="text-foreground">{configResult.backup_dir}</code>
                </p>
              )}
              {configResult.profile_dir && (
                <p className="text-muted-foreground break-all">Profielmap: <code className="text-foreground">{configResult.profile_dir}</code></p>
              )}
            </div>
          )}
        </div>
      )}

      {/* Terugzetten (rollback) */}
      <div className="card-glass rounded-2xl p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h3 className="font-semibold text-base flex items-center gap-2">
              <RotateCcw className="w-4 h-4 text-primary" /> Back-ups &amp; Terugzetten (Rollback)
            </h3>
            <p className="text-xs text-muted-foreground mt-1">
              Zet de eerste back-up terug: je originele profiel, scene-collectie en actieve keuzes precies zoals OBS ze had vóórdat deze tool iets aanmaakte (ook als je meerdere keren hebt toegepast). Alleen bestanden uit het manifest worden hersteld of verwijderd.
            </p>
          </div>
          <Button
            variant="outline"
            onClick={() => void rollback()}
            disabled={isRollingBack || isApplying || obsRunning}
          >
            {isRollingBack ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <RotateCcw className="w-4 h-4 mr-2" />}
            {obsRunning ? 'Sluit OBS eerst af' : 'Terug naar originele staat'}
          </Button>
        </div>

        {backups.length > 0 ? (
          <div className="space-y-2 text-xs">
            <p className="text-muted-foreground">Beschikbare back-ups ({backups.length}):</p>
            {backups.slice(0, 5).map((b) => (
              <div key={b.id} className="flex items-center justify-between rounded-lg bg-muted/20 border border-border/50 px-3 py-2">
                <div className="truncate mr-3">
                  <span className="font-medium text-foreground">{b.created_at?.replace('T', ' ') || b.id}</span>
                  <span className="text-muted-foreground ml-2">({b.id})</span>
                </div>
                <Button size="sm" variant="ghost" className="text-xs h-7" onClick={() => void rollback(b.id)} disabled={isRollingBack || obsRunning}>
                  Deze herstellen
                </Button>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">Er zijn momenteel geen back-ups gevonden.</p>
        )}

        {rollbackResult && (
          <div
            className={`rounded-lg p-3.5 text-xs border ${
              rollbackResult.success ? 'border-emerald-500/30 bg-emerald-500/10' : 'border-rose-500/30 bg-rose-500/10'
            }`}
          >
            <p className="font-semibold mb-1">{rollbackResult.message || (rollbackResult.success ? 'Back-up hersteld' : 'Terugzetten mislukt')}</p>
            {rollbackResult.errors && rollbackResult.errors.map((err, i) => (
              <p key={i} className="text-rose-200">• {err}</p>
            ))}
          </div>
        )}
      </div>

      <div className="flex justify-between">
        <Button variant="outline" onClick={() => navigate('/scan')}>
          <ArrowLeft className="w-4 h-4 mr-2" /> Systeemscan
        </Button>
        <Button onClick={() => navigate('/audio')} className="gradient-primary text-primary-foreground font-semibold">
          Naar Audio Setup <ArrowRight className="w-4 h-4 ml-2" />
        </Button>
      </div>
    </div>
  );
}
