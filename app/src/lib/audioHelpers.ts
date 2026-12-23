import type {
  AudioAppCapture,
  AudioFilterConfig,
  AudioSourceKind,
  AudioPreferences,
  OptimizedSettings,
  RoutingMap,
} from '@/types';

export const AUDIO_SOURCE_KINDS: AudioSourceKind[] = ['game', 'mic', 'discord'];

export const AUDIO_TRACK_SLOTS = 4;

/** Standaardrouting (instelbaar in Audio Setup): 1 = game, 2 = mic, 3 = mic + Discord, 4 = alles. */
export const DEFAULT_ROUTING_UI: RoutingMap = {
  game: [1, 4],
  mic: [2, 3, 4],
  discord: [3, 4],
};

export const DEFAULT_TRACK_NAMES_UI = ['Game', 'Microfoon', 'Mic + Discord', 'Alles'];

export const DEFAULT_FILTER_SOURCES_UI = {
  mic: { gain_db: 3, ratio: 4, threshold_db: -18, attack_time: 6, release_time: 60, output_gain: 0, limiter_db: -1 },
  game: { gain_db: -6, ratio: 2, threshold_db: -16, attack_time: 15, release_time: 120, output_gain: 0, limiter_db: -1 },
  discord: { gain_db: -6, ratio: 3, threshold_db: -20, attack_time: 10, release_time: 80, output_gain: 0, limiter_db: -1 },
};

export const DEFAULT_APP_CAPTURE_UI: AudioAppCapture = {
  discord_enabled: true,
  discord_process: 'Discord.exe',
  game_process: '',
};

export function tracksToMask(tracks: number[] | undefined): number {
  let mask = 0;
  for (const t of tracks ?? []) {
    if (Number.isInteger(t) && t >= 1 && t <= 4) mask |= 1 << (t - 1);
  }
  return mask;
}

export function normalizeRouting(raw: unknown): RoutingMap {
  const out: RoutingMap = { mic: [], game: [], discord: [] };
  if (raw && typeof raw === 'object') {
    for (const kind of AUDIO_SOURCE_KINDS) {
      const value = (raw as Record<string, unknown>)[kind];
      if (Array.isArray(value)) {
        out[kind] = [
          ...new Set(
            value
              .filter((t): t is number => Number.isInteger(t) && (t as number) >= 1 && (t as number) <= 4)
              .map((t) => t as number),
          ),
        ].sort((a, b) => a - b);
      }
    }
  }
  return out;
}

export interface AudioSection {
  include_mix: boolean;
  track_names: string[];
  num_tracks: number;
  mic_mixers: number;
  desktop_mixers: number;
  discord_mixers: number;
  rec_tracks: number;
  routing: RoutingMap | null;
  filters?: AudioFilterConfig | null;
  app_capture?: AudioAppCapture | null;
}

/**
 * Bouw het audio-gedeelte van de berekende settings (Apply-flow).
 * - `prefs.routing` aanwezig -> 4-sporen routing-model (maskers uit de matrix, RecTracks = unie).
 * - anders -> legacy 3-sporen model (include_mix), precies zoals altijd.
 */
export function buildAudioSection(
  prefs: Pick<AudioPreferences, 'include_mix' | 'track_names' | 'routing' | 'filters' | 'app_capture'>,
  base?: Partial<AudioSection> | null,
): AudioSection {
  const track_names = [...(prefs.track_names ?? [])];

  if (prefs.routing && typeof prefs.routing === 'object') {
    const routing = normalizeRouting(prefs.routing);
    const mic_mixers = tracksToMask(routing.mic);
    const desktop_mixers = tracksToMask(routing.game);
    const discord_mixers = tracksToMask(routing.discord);
    const rec_tracks = mic_mixers | desktop_mixers | discord_mixers;
    const used = [...routing.mic, ...routing.game, ...routing.discord];
    const num_tracks = used.length > 0 ? Math.max(...used) : 1;
    return {
      include_mix: Boolean(prefs.include_mix),
      track_names,
      num_tracks,
      mic_mixers,
      desktop_mixers,
      discord_mixers,
      rec_tracks,
      routing,
      filters: prefs.filters ?? base?.filters ?? null,
      app_capture: prefs.app_capture ?? base?.app_capture ?? null,
    };
  }

  const include_mix = Boolean(prefs.include_mix);
  const mic_mixers = include_mix ? 5 : 1;
  const desktop_mixers = include_mix ? 6 : 2;
  return {
    include_mix,
    track_names,
    num_tracks: 3,
    mic_mixers,
    desktop_mixers,
    discord_mixers: 0,
    rec_tracks: include_mix ? 7 : 3,
    routing: null,
    filters: prefs.filters ?? base?.filters ?? null,
    app_capture: prefs.app_capture ?? base?.app_capture ?? null,
  };
}

/**
 * Werk `settings.audio` bij zodat de Apply-flow meteen hetzelfde model gebruikt als de
 * Audio-pagina: opgeslagen voorkeuren (routing/filters/app_capture) bovenop de huidige
 * berekende settings, met een fallback naar de waarden die al in `settings.audio` staan.
 */
export function syncAudioIntoSettings(
  settings: OptimizedSettings,
  audioPrefs: Partial<AudioPreferences> | null | undefined,
): OptimizedSettings {
  const base = settings.audio;
  const pick = <V>(fromPrefs: V | null | undefined, fromBase: V | null | undefined): V | null =>
    fromPrefs !== undefined ? (fromPrefs ?? null) : (fromBase ?? null);
  const prefs = {
    include_mix: audioPrefs?.include_mix ?? base.include_mix ?? true,
    track_names: audioPrefs?.track_names ?? base.track_names ?? [],
    routing: pick(audioPrefs?.routing, base.routing),
    filters: pick(audioPrefs?.filters, base.filters),
    app_capture: pick(audioPrefs?.app_capture, base.app_capture),
  };
  const section = buildAudioSection(prefs, base);
  return { ...settings, audio: { ...base, ...section } };
}
