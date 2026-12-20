import type { AudioPreferences, OptimizedSettings } from '@/types';

export function buildAudioSection(
  includeMix: boolean,
  trackNames: string[],
  base?: Partial<OptimizedSettings['audio']>,
): OptimizedSettings['audio'] {
  const cleanNames = [0, 1, 2].map((i) => {
    const candidate = trackNames[i];
    return typeof candidate === 'string' && candidate.trim().length > 0
      ? candidate.trim()
      : ['Microfoon', 'Systeemgeluid', 'Mix'][i];
  });
  return {
    sample_rate: base?.sample_rate ?? 48000,
    channels: base?.channels ?? 2,
    num_tracks: includeMix ? 3 : 2,
    include_mix: includeMix,
    track_names: cleanNames,
    rec_tracks: includeMix ? 7 : 3,
    mic_mixers: includeMix ? 5 : 1,
    desktop_mixers: includeMix ? 6 : 2,
    channel_setup: (base?.channels ?? 2) === 1 ? 'Mono' : 'Stereo',
  };
}

/**
 * Past de meest recente opgeslagen audio-voorkeuren van GET /api/audio toe op
 * het settings-object zodat /api/apply precies de keuze van de Audio-pagina toepast.
 */
export async function syncAudioIntoSettings(
  settings: OptimizedSettings,
  fallbackPrefs?: AudioPreferences | null,
): Promise<OptimizedSettings> {
  let prefs: AudioPreferences = fallbackPrefs ?? {
    include_mix: settings.audio.include_mix,
    track_names: settings.audio.track_names,
  };
  try {
    const resp = await fetch('/api/audio', { headers: { Accept: 'application/json' } });
    if (resp.ok) {
      const body = (await resp.json()) as Partial<AudioPreferences>;
      if (typeof body.include_mix === 'boolean' && Array.isArray(body.track_names)) {
        prefs = {
          include_mix: body.include_mix,
          track_names: body.track_names.slice(0, 3),
        };
      }
    }
  } catch {
    // Als de backend tijdelijk niet bereikbaar is op /api/audio, val terug op context/fallback.
  }

  return {
    ...settings,
    audio: buildAudioSection(prefs.include_mix, prefs.track_names, settings.audio),
  };
}
