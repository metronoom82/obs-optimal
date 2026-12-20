// Hardware-informatie types

export interface CPUInfo {
  name: string;
  physical_cores: number;
  logical_cores: number;
  architecture: string;
  frequency_mhz: number;
  max_frequency_mhz: number;
}

export interface RAMInfo {
  total_gb: number;
  available_gb: number;
  used_gb: number;
  used_percent: number;
}

export interface GPUInfo {
  name: string;
  vendor: string;
  vram_mb: number;
  driver_version: string;
  load_percent: number;
}

export interface OSInfo {
  name: string;
  version: string;
  build: string;
  platform: string;
  is_64bit: boolean;
}

export interface CodecSupport {
  h264: { decode: boolean; encode: boolean };
  hevc: { decode: boolean; encode: boolean };
  av1: { decode: boolean; encode: boolean };
}

export interface SystemScan {
  cpu: CPUInfo;
  ram: RAMInfo;
  gpus: GPUInfo[];
  os: OSInfo;
  encoders: string[];
  codecs: CodecSupport;
  obs_installation: string | null;
  obs_version: string | null;
  profile: string;
}

// OBS-instellingen types

export interface VideoSettings {
  base_res: string;
  output_res: string;
  fps: number;
  downscale_filter: string;
}

export interface OutputSettings {
  encoder: string;
  rate_control: string;
  cqp: number | null;
  bitrate: number | null;
  preset: string;
  profile: string;
  keyint: number;
  format: string;
}

export interface AudioSettings {
  sample_rate: number;
  channels: number;
  num_tracks: number;
  track_names: string[];
}

export interface OptimizedSettings {
  video: VideoSettings;
  output: OutputSettings;
  audio: AudioSettings;
  profile: {
    level: string;
    description: string;
  };
  estimated_size_gb_per_hour: number;
}

// Configuratie types

export interface ConfigStep {
  name: string;
  status: 'pending' | 'running' | 'success' | 'error';
  message?: string;
}

export interface ConfigResult {
  success: boolean;
  backup_dir: string | null;
  profile_dir: string;
  errors: string[];
  steps: Record<string, boolean>;
}

// App-state types

export type AppStep = 'home' | 'scan' | 'optimize' | 'configure' | 'audio' | 'complete';

export interface AppState {
  currentStep: AppStep;
  scanResult: SystemScan | null;
  settings: OptimizedSettings | null;
  configResult: ConfigResult | null;
  isLoading: boolean;
  error: string | null;
}
