import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router';
import {
  Headphones,
  Mic,
  Volume2,
  Gamepad2,
  MessageSquare,
  SlidersHorizontal,
  Save,
  CheckCircle2,
  AlertTriangle,
  ArrowLeft,
  Home,
  PlayCircle,
  Info,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Switch } from '@/components/ui/switch';
import { useApp } from '@/hooks/useApp';
import { buildAudioSection } from '@/lib/audioHelpers';
import {
  AUDIO_SOURCE_KINDS,
  DEFAULT_APP_CAPTURE_UI,
  DEFAULT_FILTER_SOURCES_UI,
  DEFAULT_ROUTING_UI,
  DEFAULT_TRACK_NAMES_UI,
  normalizeRouting,
  tracksToMask,
} from '@/lib/audioHelpers';
import type {
  AudioAppCapture,
  AudioConfigResponse,
  AudioFilterConfig,
  AudioFilterPresets,
  AudioFilterRanges,
  AudioSourceKind,
  AudioSaveResponse,
  RoutingMap,
} from '@/types';

const KIND_META: Record<AudioSourceKind, { label: string; icon: typeof Mic; hint: string }> = {
  game: { label: 'Game / systeemgeluid', icon: Volume2, hint: 'Bureaubladgeluid + je game-bronnen' },
  mic: { label: 'Microfoon', icon: Mic, hint: 'Ongemixte microfoon-input' },
  discord: { label: 'Discord', icon: MessageSquare, hint: 'Alleen Discord (via App Audio Capture)' },
};

const PRESET_LABELS: Record<string, string> = {
  uit: 'Uit',
  standaard: 'Standaard',
  zacht: 'Zacht',
  strak: 'Strak',
};

const SLIDER_FIELDS: { key: string; label: string }[] = [
  { key: 'gain_db', label: 'Gain (dB)' },
  { key: 'ratio', label: 'Ratio' },
  { key: 'threshold_db', label: 'Drempel (dB)' },
  { key: 'limiter_db', label: 'Limiter plafond (dB)' },
];

/** Back-up-bereiken voor als de server geen filter_ranges meestuurt (overeenkomt met backend). */
const FALLBACK_RANGES: Record<string, { min: number; max: number; step: number }> = {
  gain_db: { min: -30, max: 30, step: 0.5 },
  ratio: { min: 1, max: 32, step: 0.5 },
  threshold_db: { min: -60, max: 0, step: 0.5 },
  limiter_db: { min: -15, max: 0, step: 0.5 },
};

export default function Audio() {
  const navigate = useNavigate();
  const { audioPrefs, setAudioPrefs, settings, setSettings } = useApp();

  const [routing, setRouting] = useState<RoutingMap>(() =>
    normalizeRouting(audioPrefs?.routing ?? DEFAULT_ROUTING_UI),
  );
  const [trackNames, setTrackNames] = useState<string[]>(() => {
    const saved = audioPrefs?.track_names;
    if (Array.isArray(saved) && saved.length >= 3) {
      const names = saved.slice(0, 4).map((n) => String(n));
      while (names.length < 4) names.push(DEFAULT_TRACK_NAMES_UI[names.length]);
      return names;
    }
    const fromSettings = settings?.audio.track_names?.slice(0, 4);
    if (Array.isArray(fromSettings) && fromSettings.length >= 3) {
      const names = fromSettings.map((n) => String(n));
      while (names.length < 4) names.push(DEFAULT_TRACK_NAMES_UI[names.length]);
      return names;
    }
    return [...DEFAULT_TRACK_NAMES_UI];
  });
  const [filters, setFilters] = useState<AudioFilterConfig>(() => ({
    enabled: audioPrefs?.filters?.enabled ?? true,
    preset: audioPrefs?.filters?.preset ?? 'standaard',
    sources: {
      mic: { ...DEFAULT_FILTER_SOURCES_UI.mic, ...(audioPrefs?.filters?.sources?.mic ?? {}) },
      game: { ...DEFAULT_FILTER_SOURCES_UI.game, ...(audioPrefs?.filters?.sources?.game ?? {}) },
      discord: { ...DEFAULT_FILTER_SOURCES_UI.discord, ...(audioPrefs?.filters?.sources?.discord ?? {}) },
    },
  }));
  const [appCapture, setAppCapture] = useState<AudioAppCapture>(() => ({
    ...DEFAULT_APP_CAPTURE_UI,
    ...(audioPrefs?.app_capture ?? {}),
  }));
  const [filterPresets, setFilterPresets] = useState<AudioFilterPresets | null>(null);
  const [filterRanges, setFilterRanges] = useState<AudioFilterRanges | null>(null);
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
        const data = (await resp.json()) as AudioConfigResponse;
        if (Array.isArray(data.track_names) && data.track_names.length >= 3) {
          const names = data.track_names.slice(0, 4).map((n) => String(n));
          while (names.length < 4) names.push(DEFAULT_TRACK_NAMES_UI[names.length]);
          setTrackNames(names);
        }
        if (data.routing && typeof data.routing === 'object') {
          setRouting(normalizeRouting(data.routing));
        }
        if (data.filters && typeof data.filters === 'object') {
          setFilters((prev) => ({
            enabled: Boolean(data.filters?.enabled),
            preset: data.filters?.preset ?? prev.preset,
            sources: {
              mic: { ...prev.sources.mic, ...(data.filters?.sources?.mic ?? {}) },
              game: { ...prev.sources.game, ...(data.filters?.sources?.game ?? {}) },
              discord: { ...prev.sources.discord, ...(data.filters?.sources?.discord ?? {}) },
            },
          }));
        }
        if (data.app_capture && typeof data.app_capture === 'object') {
          setAppCapture({ ...DEFAULT_APP_CAPTURE_UI, ...data.app_capture });
        }
        if (data.filter_presets) setFilterPresets(data.filter_presets);
        if (data.filter_ranges) setFilterRanges(data.filter_ranges);
        setAudioPrefs({
          include_mix: Boolean(data.include_mix),
          track_names: data.track_names,
          routing: data.routing ?? null,
          filters: data.filters ?? null,
          app_capture: data.app_capture ?? null,
        });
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

  // Recalculate masks from the matrix.
  const masks = useMemo(
    () => ({
      mic: tracksToMask(routing.mic),
      game: tracksToMask(routing.game),
      discord: tracksToMask(routing.discord),
    }),
    [routing],
  );
  const recTracks = masks.mic | masks.game | masks.discord;
  const numTracks = Math.max(1, ...AUDIO_SOURCE_KINDS.flatMap((k) => routing[k]));

  const toggleTrack = (kind: AudioSourceKind, track: number) => {
    setRouting((prev) => {
      const cur = prev[kind];
      const next = cur.includes(track) ? cur.filter((t) => t !== track) : [...cur, track].sort((a, b) => a - b);
      return { ...prev, [kind]: next };
    });
    setSavedOk(false);
  };

  const updateName = (idx: number, value: string) => {
    setTrackNames((prev) => {
      const next = [...prev];
      while (next.length < 4) next.push(DEFAULT_TRACK_NAMES_UI[next.length]);
      next[idx] = value;
      return next;
    });
    setSavedOk(false);
  };

  const applyPreset = (preset: string) => {
    setFilters((prev) => {
      const template = filterPresets?.[preset];
      if (!template) return { ...prev, preset: preset as AudioFilterConfig['preset'] };
      return {
        enabled: true,
        preset: preset as AudioFilterConfig['preset'],
        sources: {
          mic: { ...template.mic },
          game: { ...template.game },
          discord: { ...template.discord },
        },
      };
    });
    setSavedOk(false);
  };

  const updateSourceField = (kind: AudioSourceKind, field: string, value: number) => {
    setFilters((prev) => ({
      ...prev,
      sources: {
        ...prev.sources,
        [kind]: { ...prev.sources[kind], [field]: value },
      },
    }));
    setSavedOk(false);
  };

  const save = async () => {
    setError(null);
    setSavedOk(false);

    const cleaned = [0, 1, 2, 3].map((i) => (trackNames[i] || '').trim());
    if (cleaned.some((n) => n.length === 0)) {
      setError('Vul voor alle vier de sporen een naam in (bijv. Game, Microfoon, Mic + Discord en Alles).');
      return;
    }
    const emptyKinds = AUDIO_SOURCE_KINDS.filter((k) => routing[k].length === 0);
    if (emptyKinds.length > 0) {
      setError(
        `Kies minstens één spoor voor: ${emptyKinds.map((k) => KIND_META[k].label).join(', ')}. Anders hoor je die bron nergens terug in de opname.`,
      );
      return;
    }

    setIsSaving(true);
    try {
      const payload = {
        routing,
        track_names: cleaned,
        filters,
        app_capture: appCapture,
      };
      const resp = await fetch('/api/audio', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = (await resp.json()) as Partial<AudioSaveResponse> & { detail?: string };
      if (!resp.ok || !data.success) {
        throw new Error(data.detail || `Opslaan geweigerd door server (HTTP ${resp.status}).`);
      }
      const nextPrefs = {
        include_mix: Boolean(data.include_mix ?? true),
        track_names: data.track_names ? [...data.track_names] : cleaned,
        routing: data.routing ?? routing,
        filters: data.filters ?? filters,
        app_capture: data.app_capture ?? appCapture,
      };
      if (data.track_names) setTrackNames([...data.track_names]);
      if (data.routing) setRouting(normalizeRouting(data.routing));
      setAudioPrefs(nextPrefs);

      // Werk ook bestaande berekende settings in de sessie bij zodat Apply direct klopt.
      if (settings) {
        setSettings({
          ...settings,
          audio: { ...settings.audio, ...buildAudioSection(nextPrefs, settings.audio) },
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

  const rangeOf = (field: string) =>
    filterRanges?.[field] ?? FALLBACK_RANGES[field] ?? { min: 0, max: 1, step: 0.5 };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight flex items-center gap-2.5">
            <Headphones className="w-7 h-7 text-primary" /> Audio Setup
          </h2>
          <p className="text-sm text-muted-foreground mt-1">
            Kies welk geluid naar welk audiospoor gaat, zet geluidsniveaus gelijk met filters en scheid Discord
            van je game-geluid. Alles wordt opgeslagen via <code className="text-foreground">/api/audio</code> en
            toegepast bij het configureren.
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
              Routing, filters en App Capture staan bewaard in je OBS4KOptimizer-voorkeuren en worden in één keer
              toegepast zodra je op het tabblad <strong className="text-white">Configuratie</strong> klikt op{' '}
              <strong className="text-white">Back-up maken &amp; Configuratie toepassen</strong>. (Alleen in het
              profiel <strong className="text-white">4K Optimizer</strong> en de kopie-scene-collectie — je
              originele collectie blijft ongemoeid.)
            </p>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
        {/* Linkerkaart: routing-matrix + filters + app-capture */}
        <div className="lg:col-span-3 space-y-6">
          <div className="card-glass rounded-2xl p-6 space-y-5">
            <div>
              <h3 className="text-base font-semibold flex items-center gap-2">
                <PlayCircle className="w-4 h-4 text-primary" /> Spoor-routing (welk geluid op welk spoor)
              </h3>
              <p className="text-xs text-muted-foreground mt-1">
                Standaard: <strong className="text-foreground">spoor 1 = alleen game</strong>,{' '}
                <strong className="text-foreground">spoor 2 = alleen mic</strong>,{' '}
                <strong className="text-foreground">spoor 3 = mic + Discord</strong>,{' '}
                <strong className="text-foreground">spoor 4 = complete mix</strong>. Vinkjes zijn volledig
                instelbaar; maskers en <code>RecTracks</code> worden direct berekend.
              </p>
            </div>

            {isLoading && <p className="text-xs text-muted-foreground">Opgeslagen voorkeuren laden...</p>}

            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-muted-foreground">
                    <th className="text-left font-medium py-2 pr-3">Bron</th>
                    {[0, 1, 2, 3].map((i) => (
                      <th key={i} className="font-medium py-2 px-2 text-center">
                        <div className="space-y-1">
                          <span className="block text-[11px] text-muted-foreground">Spoor {i + 1}</span>
                          <Input
                            value={trackNames[i] ?? ''}
                            onChange={(e) => updateName(i, e.target.value)}
                            placeholder={DEFAULT_TRACK_NAMES_UI[i]}
                            maxLength={60}
                            className="h-8 text-center"
                            aria-label={`Naam spoor ${i + 1}`}
                          />
                        </div>
                      </th>
                    ))}
                    <th className="font-medium py-2 pl-2 text-right">Masker</th>
                  </tr>
                </thead>
                <tbody>
                  {AUDIO_SOURCE_KINDS.map((kind) => {
                    const Icon = KIND_META[kind].icon;
                    return (
                      <tr key={kind} className="border-t border-border/60">
                        <td className="py-2.5 pr-3">
                          <div className="flex items-center gap-2">
                            <Icon className="w-4 h-4 text-primary flex-shrink-0" />
                            <div>
                              <p className="font-medium text-foreground">{KIND_META[kind].label}</p>
                              <p className="text-[10px] text-muted-foreground">{KIND_META[kind].hint}</p>
                            </div>
                          </div>
                        </td>
                        {[1, 2, 3, 4].map((track) => (
                          <td key={track} className="py-2.5 px-2 text-center">
                            <input
                              type="checkbox"
                              checked={routing[kind].includes(track)}
                              onChange={() => toggleTrack(kind, track)}
                              className="h-4 w-4 accent-primary cursor-pointer"
                              aria-label={`${KIND_META[kind].label} naar spoor ${track}`}
                            />
                          </td>
                        ))}
                        <td className="py-2.5 pl-2 text-right">
                          <code className="text-foreground bg-muted/60 rounded px-1.5 py-0.5">{masks[kind]}</code>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="rounded-xl border border-border/70 bg-muted/20 p-3 text-xs space-y-1">
              <p>
                Opgenomen sporen (<code>RecTracks</code>):{' '}
                <strong className="text-foreground">{recTracks}</strong> = sporen{' '}
                <strong className="text-foreground">
                  {[1, 2, 3, 4].filter((t) => (recTracks & (1 << (t - 1))) !== 0).join(', ') || '—'}
                </strong>{' '}
                ({numTracks} spoor/sporen in de file, namen Track1Name t/m Track{numTracks}Name).
              </p>
              <p className="text-muted-foreground">
                In OBS te zien via <em>Bewerken → Geavanceerde audio-eigenschappen</em>; in de kopie van je
                scene-collectie, nooit in je origineel.
              </p>
            </div>
          </div>

          {/* Filterketens */}
          <div className="card-glass rounded-2xl p-6 space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-base font-semibold flex items-center gap-2">
                  <SlidersHorizontal className="w-4 h-4 text-primary" /> Geluidsniveaus gelijk trekken
                </h3>
                <p className="text-xs text-muted-foreground mt-1">
                  Gain + compressor per bron, limiter als vangnet op −1 dBFS. Doel: elk spoor rond −14 LUFS, geen
                  pieken die de opname laten clippen. Filters worden in de scène-kopie geplaatst.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <span className="text-xs text-muted-foreground">Filters</span>
                <Switch
                  checked={filters.enabled}
                  onCheckedChange={(val) => {
                    setFilters((prev) => ({ ...prev, enabled: val }));
                    setSavedOk(false);
                  }}
                  aria-label="Filters aan/uit"
                />
              </div>
            </div>

            <div className="flex flex-wrap gap-2">
              {['uit', 'standaard', 'zacht', 'strak'].map((preset) => (
                <Button
                  key={preset}
                  size="sm"
                  variant={filters.preset === preset ? 'default' : 'outline'}
                  onClick={() => applyPreset(preset)}
                  className={filters.preset === preset ? 'gradient-primary text-primary-foreground' : ''}
                >
                  {PRESET_LABELS[preset] ?? preset}
                </Button>
              ))}
              <span className="text-[11px] text-muted-foreground self-center ml-1">
                Kies een preset om de waarden te vullen; schuifjes eronder zijn daarna vrij bij te stellen.
              </span>
            </div>

            {filters.enabled && (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                {AUDIO_SOURCE_KINDS.map((kind) => {
                  const Icon = KIND_META[kind].icon;
                  const src = filters.sources[kind] ?? {};
                  return (
                    <div key={kind} className="rounded-xl border border-border/70 bg-muted/20 p-3 space-y-2.5">
                      <p className="text-xs font-semibold flex items-center gap-1.5">
                        <Icon className="w-3.5 h-3.5 text-primary" /> {KIND_META[kind].label}
                      </p>
                      {SLIDER_FIELDS.map((field) => {
                        const r = rangeOf(field.key);
                        const val = Number(src[field.key as keyof typeof src] ?? r.min);
                        return (
                          <div key={field.key}>
                            <div className="flex justify-between text-[10px] text-muted-foreground">
                              <span>{field.label}</span>
                              <span className="text-foreground font-medium">{val}</span>
                            </div>
                            <input
                              type="range"
                              min={r.min}
                              max={r.max}
                              step={r.step}
                              value={val}
                              onChange={(e) => updateSourceField(kind, field.key, Number(e.target.value))}
                              className="w-full h-1 accent-primary cursor-pointer"
                              aria-label={`${KIND_META[kind].label} ${field.label}`}
                            />
                          </div>
                        );
                      })}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Application Audio Capture */}
          <div className="card-glass rounded-2xl p-6 space-y-4">
            <div>
              <h3 className="text-base font-semibold flex items-center gap-2">
                <Gamepad2 className="w-4 h-4 text-primary" /> Game en Discord scheiden (Application Audio Capture)
              </h3>
              <p className="text-xs text-muted-foreground mt-1">
                OBS scheidt geluid per programma via <em>Application Audio Capture</em>. Zo hoor je game én
                Discord door je headset (opname is gescheiden). Alleen toepassen als je game en Discord
                <strong className="text-foreground"> hetzelfde audio-apparaat</strong> gebruiken.
              </p>
            </div>

            <div className="rounded-xl border border-border/70 bg-muted/20 p-4 space-y-3">
              <div className="flex items-center justify-between gap-3">
                <div className="space-y-0.5">
                  <p className="text-sm font-medium flex items-center gap-2">
                    <MessageSquare className="w-4 h-4 text-primary" /> Discord als eigen bron
                  </p>
                  <p className="text-xs text-muted-foreground">
                    Maakt een bron <code>Discord (OBS4KOptimizer)</code> die alleen Discord-opnamet.
                  </p>
                </div>
                <Switch
                  checked={appCapture.discord_enabled}
                  onCheckedChange={(val) => {
                    setAppCapture((prev) => ({ ...prev, discord_enabled: val }));
                    setSavedOk(false);
                  }}
                  aria-label="Discord als eigen bron"
                />
              </div>
              {appCapture.discord_enabled && (
                <div>
                  <label className="text-xs font-medium text-muted-foreground block mb-1.5">
                    Discord procesnaam (bestandsnaam)
                  </label>
                  <Input
                    value={appCapture.discord_process}
                    onChange={(e) => {
                      setAppCapture((prev) => ({ ...prev, discord_process: e.target.value }));
                      setSavedOk(false);
                    }}
                    placeholder="Discord.exe"
                    maxLength={120}
                  />
                </div>
              )}
              <div>
                <label className="text-xs font-medium text-muted-foreground block mb-1.5">
                  Game-programma (leeg = geen aparte game-bron)
                </label>
                <Input
                  value={appCapture.game_process}
                  onChange={(e) => {
                    setAppCapture((prev) => ({ ...prev, game_process: e.target.value }));
                    setSavedOk(false);
                  }}
                  placeholder="bijv. mijnspel.exe"
                  maxLength={120}
                />
                <p className="text-[11px] text-muted-foreground mt-1">
                  Optioneel: maakt <code>Spel (OBS4KOptimizer)</code> aan voor één specifiek spel.
                </p>
              </div>
            </div>
          </div>

          <div className="pt-1 flex flex-wrap items-center gap-3">
            <Button
              onClick={() => void save()}
              disabled={isSaving || isLoading}
              className="gradient-primary text-primary-foreground font-semibold"
            >
              <Save className="w-4 h-4 mr-2" />
              {isSaving ? 'Opslaan...' : 'Audio voorkeuren opslaan'}
            </Button>
            <span className="text-xs text-muted-foreground">
              Opslaan bewaart alles in %LOCALAPPDATA%\OBS4KOptimizer\preferences.json; toepassen op OBS gebeurt in
              stap Configuratie (één keer: back-up + profiel + scène-kopie + routing + filters).
            </span>
          </div>
        </div>

        {/* Rechterkaart: preview + tips */}
        <div className="lg:col-span-2 space-y-5">
          {/* Preview vóór opslaan */}
          <div className="card-glass rounded-2xl p-5 space-y-3">
            <h3 className="text-sm font-semibold flex items-center gap-2">
              <Info className="w-4 h-4 text-primary" /> Preview (wat gaat er gebeuren?)
            </h3>
            <div className="overflow-x-auto">
              <table className="w-full text-[11px]">
                <thead>
                  <tr className="text-muted-foreground">
                    <th className="text-left font-medium py-1 pr-2">Bron</th>
                    {[0, 1, 2, 3].map((i) => (
                      <th key={i} className="font-medium py-1 px-1 text-center">
                        {trackNames[i] || `S${i + 1}`}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {AUDIO_SOURCE_KINDS.map((kind) => (
                    <tr key={kind} className="border-t border-border/60">
                      <td className="py-1.5 pr-2 text-foreground">{KIND_META[kind].label}</td>
                      {[1, 2, 3, 4].map((track) => (
                        <td key={track} className="py-1.5 px-1 text-center">
                          {routing[kind].includes(track) ? (
                            <span className="text-emerald-400">●</span>
                          ) : (
                            <span className="text-muted-foreground/40">·</span>
                          )}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="text-[11px] text-muted-foreground space-y-1 border-t border-border/60 pt-2">
              <p>
                RecTracks: <strong className="text-foreground">{recTracks}</strong> · maskers mic/game/discord:{' '}
                <strong className="text-foreground">
                  {masks.mic}/{masks.game}/{masks.discord}
                </strong>
              </p>
              <p>
                Filters:{' '}
                <strong className="text-foreground">
                  {filters.enabled ? `aan (${PRESET_LABELS[filters.preset] ?? filters.preset})` : 'uit'}
                </strong>
                {filters.enabled && (
                  <>
                    {' '}
                    — limiter plafond{' '}
                    <strong className="text-foreground">{filters.sources.mic?.limiter_db ?? -1} dB</strong>, mic
                    gain <strong className="text-foreground">{filters.sources.mic?.gain_db ?? 0} dB</strong>
                  </>
                )}
              </p>
              <p>
                App Capture:{' '}
                <strong className="text-foreground">
                  {appCapture.discord_enabled && appCapture.discord_process
                    ? `Discord (${appCapture.discord_process})`
                    : 'Discord uit'}
                  {appCapture.game_process ? ` + spel (${appCapture.game_process})` : ''}
                </strong>
              </p>
            </div>
          </div>

          {/* Discord-tip */}
          <div className="rounded-xl border border-sky-500/40 bg-sky-500/10 p-5 space-y-2 text-xs leading-relaxed">
            <p className="font-semibold text-sky-200 flex items-center gap-2">
              <MessageSquare className="w-4 h-4" /> Tip: zet automatische gain in Discord UIT
            </p>
            <p className="text-sky-100/90">
              Discord heeft standaard <em>Automatische geluidsregeling</em> aan, wat je mic steeds zachter en
              harder duwt. Dat vecht tegen onze compressor. Zet in Discord:{' '}
              <strong>Instellingen → Apparaat → Automatische geluidsregeling</strong> uit, en zet{' '}
              <strong>Ruisfilter</strong> en <strong>Echo-onderdrukking</strong> ook uit. Wij regelen de niveaus
              dan in OBS — met vaste, voorspelbare waarden.
            </p>
          </div>

          <div className="card-glass rounded-2xl p-5 space-y-3 text-xs text-muted-foreground leading-relaxed">
            <h3 className="text-sm font-semibold text-foreground">Hoe zit dit in OBS in elkaar?</h3>
            <ol className="list-decimal pl-4 space-y-1.5">
              <li>
                <strong className="text-foreground">Welke sporen de opname bevat</strong> — de{' '}
                <code className="text-foreground">RecTracks</code>-bitmask in{' '}
                <code className="text-foreground">basic.ini</code>. Deze tool zet dat op{' '}
                <strong className="text-foreground">{recTracks}</strong> (sporen{' '}
                {[1, 2, 3, 4].filter((t) => (recTracks & (1 << (t - 1))) !== 0).join(', ')}).
              </li>
              <li>
                <strong className="text-foreground">Welke bron naar welke track gaat</strong> — de{' '}
                <code className="text-foreground">mixers</code>-bitmask op elke bron in de scene-collectie,
                aangepast in de <strong className="text-foreground">kopie</strong> (
                <code>4K Optimizer.json</code>), nooit in je originele collectie.
              </li>
              <li>
                <strong className="text-foreground">Geluidsniveaus</strong> — filterketens (gain → compressor →
                limiter) op de audio-bronnen in diezelfde kopie.
              </li>
            </ol>
          </div>

          <div className="card-glass rounded-2xl p-5 space-y-3 text-xs text-muted-foreground leading-relaxed">
            <h3 className="text-sm font-semibold text-foreground">Waarom .mkv zo handig is met meerdere tracks</h3>
            <p>
              • <strong className="text-foreground">MKV ondersteunt meerdere losse audiosporen</strong> — in VLC
              via <em>Audio → Audiotrack</em> schakelen tussen game, mic en mix.
            </p>
            <p>
              • <strong className="text-foreground">MKV is robuust bij een crash:</strong> een afgebroken opname
              is meestal nog gewoon af te spelen.
            </p>
            <p>
              • <strong className="text-foreground">Voor videobewerking:</strong> remux in OBS via{' '}
              <em>Bestand → Opnames herverpakken</em> naar MP4 zonder kwaliteitsverlies.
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
