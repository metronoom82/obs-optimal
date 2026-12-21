import { createContext } from 'react';
import type {
  ApiStatus,
  AudioPreferences,
  ConfigResult,
  OptimizedSettings,
  SystemScan,
} from '@/types';

export interface AppContextValue {
  scanResult: SystemScan | null;
  setScanResult: (value: SystemScan | null) => void;
  settings: OptimizedSettings | null;
  setSettings: (value: OptimizedSettings | null) => void;
  audioPrefs: AudioPreferences | null;
  setAudioPrefs: (value: AudioPreferences | null) => void;
  configResult: ConfigResult | null;
  setConfigResult: (value: ConfigResult | null) => void;
  status: ApiStatus | null;
  statusOnline: boolean;
  refreshStatus: () => Promise<void>;
}

export const AppContext = createContext<AppContextValue | undefined>(undefined);
