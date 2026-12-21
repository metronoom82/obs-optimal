import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { AppContext } from './context';
import type { AppContextValue } from './context';
import type {
  ApiStatus,
  AudioPreferences,
  ConfigResult,
  OptimizedSettings,
  SystemScan,
} from '@/types';

const STORAGE_KEYS = {
  scanResult: 'obs4k.scanResult',
  settings: 'obs4k.settings',
  audioPrefs: 'obs4k.audioPrefs',
  configResult: 'obs4k.configResult',
};

function readSession<T>(key: string): T | null {
  try {
    const raw = sessionStorage.getItem(key);
    if (!raw) return null;
    return JSON.parse(raw) as T;
  } catch {
    return null;
  }
}

function writeSession(key: string, value: unknown) {
  try {
    if (value === null || value === undefined) {
      sessionStorage.removeItem(key);
    } else {
      sessionStorage.setItem(key, JSON.stringify(value));
    }
  } catch {
    // sessionStorage niet beschikbaar (bv. privé-modus met strakke quota): negeren.
  }
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [scanResult, setScanResultState] = useState<SystemScan | null>(() =>
    readSession<SystemScan>(STORAGE_KEYS.scanResult),
  );
  const [settings, setSettingsState] = useState<OptimizedSettings | null>(() =>
    readSession<OptimizedSettings>(STORAGE_KEYS.settings),
  );
  const [audioPrefs, setAudioPrefsState] = useState<AudioPreferences | null>(() =>
    readSession<AudioPreferences>(STORAGE_KEYS.audioPrefs),
  );
  const [configResult, setConfigResultState] = useState<ConfigResult | null>(() =>
    readSession<ConfigResult>(STORAGE_KEYS.configResult),
  );
  const [status, setStatus] = useState<ApiStatus | null>(null);
  const [statusOnline, setStatusOnline] = useState(false);

  const setScanResult = useCallback((value: SystemScan | null) => {
    setScanResultState(value);
    writeSession(STORAGE_KEYS.scanResult, value);
  }, []);

  const setSettings = useCallback((value: OptimizedSettings | null) => {
    setSettingsState(value);
    writeSession(STORAGE_KEYS.settings, value);
  }, []);

  const setAudioPrefs = useCallback((value: AudioPreferences | null) => {
    setAudioPrefsState(value);
    writeSession(STORAGE_KEYS.audioPrefs, value);
  }, []);

  const setConfigResult = useCallback((value: ConfigResult | null) => {
    setConfigResultState(value);
    writeSession(STORAGE_KEYS.configResult, value);
  }, []);

  const refreshStatus = useCallback(async () => {
    try {
      const resp = await fetch('/api/status', { headers: { Accept: 'application/json' } });
      if (!resp.ok) {
        setStatusOnline(false);
        return;
      }
      const data = (await resp.json()) as ApiStatus;
      setStatus(data);
      setStatusOnline(true);
    } catch {
      setStatusOnline(false);
    }
  }, []);

  useEffect(() => {
    const kickoff = window.setTimeout(() => {
      void refreshStatus();
    }, 0);
    const timer = window.setInterval(() => {
      void refreshStatus();
    }, 10000);
    return () => {
      window.clearTimeout(kickoff);
      window.clearInterval(timer);
    };
  }, [refreshStatus]);

  const value: AppContextValue = useMemo(
    () => ({
      scanResult,
      setScanResult,
      settings,
      setSettings,
      audioPrefs,
      setAudioPrefs,
      configResult,
      setConfigResult,
      status,
      statusOnline,
      refreshStatus,
    }),
    [
      scanResult,
      setScanResult,
      settings,
      setSettings,
      audioPrefs,
      setAudioPrefs,
      configResult,
      setConfigResult,
      status,
      statusOnline,
      refreshStatus,
    ],
  );

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}
