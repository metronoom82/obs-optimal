// Type-definities die exact overeenkomen met de FastAPI-backend (api_server.py / optimizer.py)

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
  source?: string;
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
  obs_executable?: string | null;
  obs_version: string | null;
  obs_config_dir?: string;
  obs_config_found?: boolean;
  obs_running?: boolean;
  obs_profiles?: string[];
  obs_scenes?: string[];
  profile: string;
  warnings?: string[];
}

export interface VideoSettings {
  base_res: string;
  output_res: string;
  fps: number;
  downscale_filter: string;
  color_space?: string;
  color_range?: string;
}

export interface OutputSettings {
  encoder: string;
  obs_encoder: string;
  rate_control: string;
  cqp: number | null;
  crf: number | null;
  icq_quality: number | null;
  bitrate: number | null;
  estimated_bitrate_kbps?: number;
  preset: string | null;
  profile: string | null;
  keyint_sec: number;
  format: string;
  encoder_settings: Record<string, string | number>;
}

export interface AudioSettings {
  sample_rate: number;
  channels: number;
  num_tracks: number;
  include_mix: boolean;
  track_names: string[];
  rec_tracks?: number;
  mic_mixers?: number;
  desktop_mixers?: number;
  channel_setup?: string;
}

export interface OptimizedSettings {
  profile: string;
  profile_label?: string;
  description?: string;
  video: VideoSettings;
  output: OutputSettings;
  audio: AudioSettings;
  estimated_size_gb_per_hour: number;
  warnings?: string[];
}

export interface StepResult {
  name: string;
  success: boolean;
  message: string;
}

export interface ConfigResult {
  success: boolean;
  backup_dir: string | null;
  profile_dir: string | null;
  scene_collection: string | null;
  scene_collection_path?: string | null;
  config_found: boolean;
  errors: string[];
  warnings?: string[];
  steps: StepResult[];
  error?: string | null;
}

export interface RollbackResult {
  success: boolean;
  restored?: number;
  deleted?: number;
  errors: string[];
  message?: string;
  error?: string | null;
}

export interface AudioPreferences {
  include_mix: boolean;
  track_names: string[];
}

export interface AudioSaveResponse extends AudioPreferences {
  success: boolean;
}

export interface ApiStatus {
  name: string;
  version: string;
  obs_running: boolean;
  obs_config_dir?: string;
  obs_config_found?: boolean;
  backups_count?: number;
  target_profile?: string;
}

export interface BackupInfo {
  id: string;
  created_at: string;
  path: string;
  file_count?: number;
}

export interface OptimizePreferences {
  profile?: string;
  target_resolution?: string;
  target_fps?: number;
  record_format?: string;
}
