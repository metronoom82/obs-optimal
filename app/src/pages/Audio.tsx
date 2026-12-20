import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router';
import { Headphones, Mic, Volume2, Disc3, Save, CheckCircle2, AlertTriangle, ArrowLeft, Home, PlayCircle } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Switch } from '@/components/ui/switch';
import { useApp } from '@/hooks/useApp';
import { buildAudioSection } from '@/lib/audioHelpers';
import type { AudioPreferences, AudioSaveResponse } from '@/types';

export default function Audio() {
  const navigate = useNavigate();
  const { audioPrefs, setAudioPrefs, settings, setSettings } = useApp();

  const [includeMix, setIncludeMix] = useState<boolean>(() => audioPrefs?.include_mix ?? settings?.audio.include_mix ?? true);
  const [trackNames, setTrackNames] = useState<string[]>(() =>
    audioPrefs?.track_names?.length === 3
      ? [...audioPrefs.track_names]
      : [...(settings?.audio.track_names?.slice(0, 3) || ['Microfoon', 'Systeemgeluid', 'Mix'])],
  );
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isSaving, setIsSaving] = useState<boolean>(false);
  const [savedOk, setSavedOk] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const load = async () => {
      try {
        const resp = await fetch('/api/audio', {
          headers: { Accept: 'application/json' },
          signal: controller.signal,
        });
        if (!resp.ok) throw new Error(`Server gaf HTTP ${resp.status}`);
        const data = (await resp.json()) as AudioPreferences;
        if (Array.isArray(data.track_names) && data.track_names.length === 3) {
          setTrackNames(data.track_names.map((n) => String(n)));
        }
        if (typeof data.include_mix === 'boolean') {
          setIncludeMix(data.include_mix);
        }
        setAudioPrefs({ include_mix: Boolean(data.include_mix), track_names: data.track_names });
      } catch (e) {
        if (controller.signal.aborted) return;
        const msg = e instanceof Error ? e.message : String(e);
        setError(`Kon opgeslagen audio-voorkeuren niet ophalen via /api/audio: ${msg}`);
      } finally {
        if (!controller.signal.aborted) setIsLoading(false);
      }
    };
    const t = window.setTimeout(() => {
      void load();
    }, 0);
    return () => {
      window.clearTimeout(t);
      controller.abort();
    };
  }, [setAudioPrefs]);

  const save = async () => {
    setError(null);
    setSavedOk(false);

    const cleaned = [0, 1, 2].map((i) => (trackNames[i] || '').trim());
    if (cleaned.some((n) => n.length === 0)) {
      setError('Vul voor alle drie de sporen een naam in (bijv. Microfoon, Systeemgeluid en Mix).');
      return;
    }

    setIsSaving(true);
    try {
      const resp = await fetch('/api/audio', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ include_mix: includeMix, track_names: cleaned }),
      });
      const data = (await resp.json()) as Partial<AudioSaveResponse> & { detail?: string };
      if (!resp.ok || !data.success) {
        throw new Error(data.detail || `Opslaan geweigerd door server (HTTP ${resp.status}).`);
      }
      const nextPrefs = {
        include_mix: Boolean(data.include_mix),
        track_names: data.track_names ? [...data.track_names] : cleaned,
      };
      setTrackNames(nextPrefs.track_names);
      setIncludeMix(nextPrefs.include_mix);
      setAudioPrefs(nextPrefs);

      // Werk ook bestaande berekende settings in de sessie bij zodat Apply direct klopt.
      if (settings) {
        setSettings({
          ...settings,
          audio: buildAudioSection(nextPrefs.include_mix, nextPrefs.track_names, settings.audio),
        });
      }

      setSavedOk(true);
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      setError(`Kon audio-voorkeuren niet opslaan: ${msg}`);
    } finally {
      setIsSaving(false);
    }
  };

  const updateName = (idx: number, value: string) => {
    const next = [...trackNames];
    while (next.length < 3) next.push(['Microfoon', 'Systeemgeluid', 'Mix'][next.length]);
    next[idx] = value;
    setTrackNames(next);
    setSavedOk(false);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight flex items-center gap-2.5">
            <Headphones className="w-7 h-7 text-primary" /> Audio Setup
          </h2>
          <p className="text-sm text-muted-foreground mt-1">
            Kies welke audio-sporen OBS opneemt. Je keuze wordt echt opgeslagen (<code className="text-foreground">/api/audio</code>) en toegepast bij het configureren.
          </p>
        </div>
        <Button variant="outline" onClick={() => navigate('/configure')}>
          Naar Configuratie
        </Button>
      </div>

      {error && (
        <div className="rounded-xl border border-destructive/50 bg-destructive/10 p-4 flex items-start gap-3">
          <AlertTriangle className="w-5 h-5 text-destructive flex-shrink-0 mt-0.5" />
          <p className="text-xs text-foreground leading-relaxed">{error}</p>
        </div>
      )}

      {savedOk && (
        <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-4 flex items-start gap-3">
          <CheckCircle2 className="w-5 h-5 text-emerald-400 flex-shrink-0 mt-0.5" />
          <div className="text-xs space-y-1">
            <p className="font-semibold text-emerald-200 text-sm">Audio-voorkeuren opgeslagen!</p>
            <p className="text-emerald-100/90 leading-relaxed">
              Deze keuze staat bewaard in je OBS4KOptimizer-voorkeuren en wordt meegenomen zodra je op het tabblad
              <strong className="text-white"> Configuratie</strong> klikt op <strong className="text-white">Back-up maken &amp; Configuratie toepassen</strong>.
              (Let op: dit gebeurt alleen in het profiel <strong className="text-white">4K Optimizer</strong> en de kopie-scene-collectie.)
            </p>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
        {/* Linkerkaart: keuzes */}
        <div className="lg:col-span-3 card-glass rounded-2xl p-6 space-y-6">
          <div>
            <h3 className="text-base font-semibold">Spoorinstelling voor opnemen</h3>
            <p className="text-xs text-muted-foreground mt-1">
              OBS zet het geluid van bronnen naar sporen via een bitmask (track 1 = 1, track 2 = 2, track 3 = 4). Welke sporen in de videofile terechtkomen regelt <code className="text-foreground">RecTracks</code> in <code className="text-foreground">basic.ini</code>.
            </p>
          </div>

          {isLoading && <p className="text-xs text-muted-foreground">Opgeslagen voorkeuren laden...</p>}

          <div className="rounded-xl border border-border/70 bg-muted/20 p-4 flex items-start justify-between gap-4">
            <div className="space-y-1">
              <p className="font-semibold text-sm flex items-center gap-2">
                <Disc3 className="w-4 h-4 text-primary" /> Mix-spoor mee-opnemen (Spoor 3)
              </p>
              <p className="text-xs text-muted-foreground leading-relaxed max-w-md">
                <strong className="text-foreground">Aan:</strong> er worden 3 sporen opgenomen — microfoon apart op spoor 1, systeemgeluid apart op spoor 2 en een mix van beide samen op spoor 3.<br />
                <strong className="text-foreground">Uit:</strong> er worden 2 sporen opgenomen (alleen microfoon op spoor 1 en systeemgeluid op spoor 2).
              </p>
            </div>
            <Switch
              checked={includeMix}
              onCheckedChange={(val) => {
                setIncludeMix(val);
                setSavedOk(false);
              }}
              aria-label="Mix-spoor mee-opnemen"
            />
          </div>

          <div className="space-y-4">
            <div>
              <label className="text-xs font-medium text-muted-foreground flex items-center gap-1.5 mb-1.5">
                <Mic className="w-3.5 h-3.5 text-primary" /> Spoor 1 — Microfoon label (Track1Name)
              </label>
              <Input
                value={trackNames[0] ?? ''}
                onChange={(e) => updateName(0, e.target.value)}
                placeholder="Microfoon"
                maxLength={60}
              />
              <p className="text-[11px] text-muted-foreground mt-1">
                Microfoon-bronnen krijgen mixers = {includeMix ? '5 (bits 1 + 4: spoor 1 én spoor 3)' : '1 (alleen spoor 1)'}.
              </p>
            </div>

            <div>
              <label className="text-xs font-medium text-muted-foreground flex items-center gap-1.5 mb-1.5">
                <Volume2 className="w-3.5 h-3.5 text-primary" /> Spoor 2 — Systeemgeluid label (Track2Name)
              </label>
              <Input
                value={trackNames[1] ?? ''}
                onChange={(e) => updateName(1, e.target.value)}
                placeholder="Systeemgeluid"
                maxLength={60}
              />
              <p className="text-[11px] text-muted-foreground mt-1">
                Bureaubladgeluid-bronnen krijgen mixers = {includeMix ? '6 (bits 2 + 4: spoor 2 én spoor 3)' : '2 (alleen spoor 2)'}.
              </p>
            </div>

            <div>
              <label className="text-xs font-medium text-muted-foreground flex items-center gap-1.5 mb-1.5">
                <PlayCircle className="w-3.5 h-3.5 text-primary" /> Spoor 3 — Mix label (Track3Name){!includeMix ? ' (nu niet opgenomen in de video)' : ''}
              </label>
              <Input
                value={trackNames[2] ?? ''}
                onChange={(e) => updateName(2, e.target.value)}
                placeholder="Mix"
                maxLength={60}
              />
              <p className="text-[11px] text-muted-foreground mt-1">
                Opgenomen tracks bitmask (<code>RecTracks</code>): <strong className="text-foreground">{includeMix ? '7' : '3'}</strong>{' '}
                ({includeMix ? 'sporen 1, 2 en 3 worden in de MKV/muxer gestopt' : 'alleen sporen 1 en 2 worden in de video gestopt'}).
              </p>
            </div>
          </div>

          <div className="pt-2 flex flex-wrap items-center gap-3">
            <Button onClick={() => void save()} disabled={isSaving || isLoading} className="gradient-primary text-primary-foreground font-semibold">
              <Save className="w-4 h-4 mr-2" />
              {isSaving ? 'Opslaan...' : 'Audio voorkeuren opslaan'}
            </Button>
            <span className="text-xs text-muted-foreground">
              Opslaan slaat je keuze direct op in het geheugen van de tool (%LOCALAPPDATA%\OBS4KOptimizer\preferences.json); toepassen op OBS gebeurt in stap Configuratie.
            </span>
          </div>
        </div>

        {/* Rechterkaart: uitleg OBS */}
        <div className="lg:col-span-2 space-y-5">
          <div className="card-glass rounded-2xl p-5 space-y-3 text-xs text-muted-foreground leading-relaxed">
            <h3 className="text-sm font-semibold text-foreground">Hoe zit dit in OBS in elkaar?</h3>
            <p>
              OBS kent twee dingen die vaak door elkaar worden gehaald:
            </p>
            <ol className="list-decimal pl-4 space-y-1.5">
              <li>
                <strong className="text-foreground">Welke sporen de opname bevat</strong> — bepaald door de <code className="text-foreground">RecTracks</code> bitmask
                in <code className="text-foreground">basic.ini</code> onder <code>[AdvOut]</code>. Deze tool zet dat op{' '}
                <strong className="text-foreground">{includeMix ? '7 (tracks 1–3)' : '3 (tracks 1–2)'}</strong>.
              </li>
              <li>
                <strong className="text-foreground">Welke bron naar welke track gaat</strong> — bepaald door de <code className="text-foreground">mixers</code> bitmask
                op elke bron in je scene-collectie (in OBS te zien via <em>Bewerken → Geavanceerde audio-eigenschappen</em>). Deze tool past dat aan
                in de <strong className="text-foreground">kopie</strong> van je scene-collectie (<code>4K Optimizer.json</code>), nooit in je originele collectie.
              </li>
            </ol>
            <p>
              Belangrijk: bronnen die niet standaard microfoon of bureaubladgeluid zijn (bijv. een losse browser-bron of een game-capture met eigen audio)
              laten we ongemoeid, zodat hun eigen mixer-instellingen niet onbedoeld worden overschreven. Zet die zo nodig zelf aan op track 3 in OBS als je ze in de mix wilt horen.
            </p>
          </div>

          <div className="card-glass rounded-2xl p-5 space-y-3 text-xs text-muted-foreground leading-relaxed">
            <h3 className="text-sm font-semibold text-foreground">Waarom .mkv zo handig is met meerdere tracks</h3>
            <p>
              • <strong className="text-foreground">MKV ondersteunt meerdere losse audiosporen</strong> (spoor 1 = mic, spoor 2 = geluid, spoor 3 = mix).
              Wanneer een programma zoals VLC een MKV afspelt, kun je via <em>Audio → Audiotrack</em> schakelen.
            </p>
            <p>
              • <strong className="text-foreground">MKV is robuust bij een crash:</strong> als OBS of je PC onverwacht afsluit tijdens het opnemen is een MKV meestal nog gewoon af te spelen.
            </p>
            <p>
              • <strong className="text-foreground">Voor videobewerking (Premiere Pro, DaVinci Resolve):</strong> niet alle programma&apos;s importeren MKV netjes.
              Gebruik dan in OBS <em>Bestand → Opnames herverpakken (Remux Recordings)</em> om je MKV zonder kwaliteitsverlies om te zetten naar MP4.
              (Daarna kun je in je videoprogramma de losse audiotracks selecteren.)
            </p>
          </div>
        </div>
      </div>

      <div className="flex items-center justify-between pt-2">
        <Button variant="outline" onClick={() => navigate('/configure')}>
          <ArrowLeft className="w-4 h-4 mr-2" /> Terug naar Configuratie
        </Button>
        <Button variant="ghost" onClick={() => navigate('/')}>
          <Home className="w-4 h-4 mr-2" /> Naar start
        </Button>
      </div>
    </div>
  );
}
