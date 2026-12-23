"""
Optimalisatie-logica voor OBS 4K Optimizer.

Bepaalt echte, in OBS geldige encoder-ID's en encoder-instellingen.

Bronverificatie OBS Studio:
- basic.ini:
  * [Video] BaseCX, BaseCY, OutputCX, OutputCY, FPSType=0, FPSCommon, ScaleType
    (lanczos, bicubic, area, bilinear). Als Base == Output is ScaleType bijna niet
    van toepassing, maar veld is geldig.
  * [Output] Mode=Advanced (we doen [Output] Mode=Advanced zodat [AdvOut] geldt!)
  * [AdvOut] RecType=Standard, RecFormat2 (bv. 'mkv'), RecEncoder = OBS encoder ID,
    RecTracks = bitmask van op te nemen sporen.
  * [Audio] SampleRate (48000), ChannelSetup ('Stereo', NIET '2.0').
- recordEncoder.json in de profielmap:
  Wordt door OBS AdvancedOutput direct naar obs_encoder_update(...) gestuurd.
  Geldige keys per OBS encoder ID (geverifieerd):
  * NVENC (obs_nvenc_h264_tex, obs_nvenc_hevc_tex, obs_nvenc_av1_tex):
      rate_control ("CQP"), cqp (int 0..51), preset ("p1".."p7"), profile
      ("high" bij H.264, "main" bij HEVC en AV1), keyint_sec (int, seconden).
  * AMF (h264_texture_amf, h265_texture_amf):
      rate_control ("CQP"), cqp, preset ("quality"/"balanced"/"speed"),
      keyint_sec. profile alleen bij H.264 ("high") — NIET bij h265_texture_amf!
  * QSV (obs_qsv11_v2, obs_qsv11_hevc):
      rate_control ("ICQ"), icq_quality (int 1..51), target_usage ("TU1".."TU7"),
      keyint_sec, profile ("high" bij H.264, "main" bij HEVC). GEEN 'preset' key!
  * x264 (obs_x264):
      rate_control ("CRF"), crf (int 0..51, NIET 'cqp'!), preset ("veryfast", enz.),
      profile ("high"), keyint_sec.
"""

import copy
import math
from typing import Any, Dict, List, Optional, Tuple

from .audio_setup import build_audio_settings
from .constants import (
    DEFAULT_TRACK_NAMES,
    ENCODER_OBS_IDS,
    ENCODER_TIER_SETTINGS,
    OBS_ENCODER_TO_TYPE,
    PROFILE_SETTINGS,
    VALID_OBS_REC_FORMATS,
    VALID_SCALE_FILTERS,
    VENDOR_ENCODER_PRIORITY,
    EncoderType,
    ProfileLevel,
)
from .logger import get_logger
from . import utils

logger = get_logger()


def resolve_encoder_type(value: Any) -> Optional[str]:
    """Zet een interne encoder-naam ('nvenc_hevc') of OBS ID ('obs_nvenc_hevc_tex') om naar interne sleutel."""
    if value is None:
        return None
    if isinstance(value, EncoderType):
        return value.value
    if not isinstance(value, str):
        return None
    s = value.strip()
    if s in ENCODER_OBS_IDS.values():
        # Exacte OBS IDs eerst (bijv. obs_nvenc_hevc_tex -> nvenc_hevc)
        mapped = OBS_ENCODER_TO_TYPE.get(s)
        if mapped:
            return mapped
    low = s.lower()
    for et in EncoderType:
        if et.value == low:
            return et.value
    # OBS ID case-insensitive
    for k, v in ENCODER_OBS_IDS.items():
        if v.lower() == low:
            return k
    return None


def encoder_family(encoder_key: str) -> str:
    if encoder_key.startswith("nvenc_"):
        return "nvenc"
    if encoder_key.startswith("amf_"):
        return "amf"
    if encoder_key.startswith("qsv_"):
        return "qsv"
    return "x264"


def resolve_profile_level(scan_result: Dict[str, Any], preferences: Dict[str, Any]) -> ProfileLevel:
    for source, key in ((preferences, "profile"), (scan_result, "profile")):
        val = source.get(key)
        if val is None:
            continue
        if isinstance(val, ProfileLevel):
            return val
        if isinstance(val, dict):
            val = val.get("level") or val.get("name")
        if isinstance(val, str):
            clean = val.strip().lower()
            if "." in clean:
                clean = clean.split(".")[-1].strip().lower()
            try:
                return ProfileLevel(clean)
            except ValueError:
                continue
    return ProfileLevel.MEDIUM


def _infer_possible_encoders_from_scan(scan_result: Dict[str, Any]) -> Optional[List[str]]:
    """
    Bepaal de set ondersteunde interne encoders.
    - Als `encoders` expliciet in scan_result staat, gebruiken we die lijst.
    - Anders leiden we logische kandidaten af uit de gedetecteerde GPU's (handig voor
      een handmatig samengestelde scan_result in CLI/tests).
    """
    encs = scan_result.get("encoders")
    if isinstance(encs, list):
        out: List[str] = []
        for e in encs:
            r = resolve_encoder_type(e)
            if r and r not in out:
                out.append(r)
        return out

    # `encoders` niet aanwezig -> afleiden uit GPU's
    gpus = scan_result.get("gpus")
    if not isinstance(gpus, list) or not gpus:
        return None  # geen informatie: laat profiel-standaard beslissen (met x264 fallback indien software)

    possible: List[str] = []
    vendors = [str(g.get("vendor", "")).upper() for g in gpus if isinstance(g, dict)]
    names = [str(g.get("name", "")) for g in gpus if isinstance(g, dict)]

    for et in VENDOR_ENCODER_PRIORITY["NVIDIA"]:
        if "NVIDIA" in vendors and et.value != "nvenc_av1":
            possible.append(et.value)
    if "INTEL" in vendors:
        possible.extend(["qsv_h264", "qsv_hevc"])
    if "AMD" in vendors:
        possible.extend(["amf_h264", "amf_hevc"])
    if not vendors or all(v == "UNKNOWN" for v in vendors):
        for n in names:
            low = n.lower()
            if "nvidia" in low or "geforce" in low or "rtx" in low:
                possible.extend(["nvenc_h264", "nvenc_hevc"])
            if "amd" in low or "radeon" in low:
                possible.extend(["amf_h264", "amf_hevc"])
            if "intel" in low or "uhd" in low:
                possible.extend(["qsv_h264", "qsv_hevc"])
    if not possible:
        return ["x264"]
    return list(dict.fromkeys(possible))


def _select_encoder(
    level: ProfileLevel,
    scan_result: Dict[str, Any],
    preferences: Dict[str, Any],
    warnings: List[str],
) -> str:
    supported = _infer_possible_encoders_from_scan(scan_result)
    gpus = scan_result.get("gpus") if isinstance(scan_result.get("gpus"), list) else []
    av1_allowed = utils.supports_nvenc_av1(gpus)

    # Profielstandaard wanneer encoder niet expliciet door gebruiker wordt gegund.
    level_default = {
        ProfileLevel.ULTRA: "nvenc_hevc",
        ProfileLevel.HIGH: "nvenc_h264",
        ProfileLevel.MEDIUM: "nvenc_h264",
        ProfileLevel.LOW: "nvenc_h264",
        ProfileLevel.IGPU: "qsv_h264",
        ProfileLevel.SOFTWARE: "x264",
    }[level]

    explicit = resolve_encoder_type(preferences.get("encoder")) if preferences.get("encoder") else None
    if preferences.get("encoder") and explicit is None:
        warnings.append(
            f"Onbekende encoder '{preferences.get('encoder')}' genegeerd; automatische selectie gebruikt."
        )

    # Als er expliciete keuze is:
    if explicit is not None:
        if explicit == "nvenc_av1" and not av1_allowed:
            # AV1 nooit op RTX 20/30 of oudere GPU's!
            fallback_candidates = [e for e in ("nvenc_hevc", "nvenc_h264") if supported is None or e in supported]
            if supported is not None and not fallback_candidates:
                fallback_candidates = [explicit_fallback_vendor(scan_result)]
            chosen = fallback_candidates[0] if fallback_candidates else "x264"
            warnings.append(
                "NVENC AV1 (obs_nvenc_av1_tex) is alleen beschikbaar op RTX 40-serie (Ada) en "
                "RTX 50-serie (Blackwell), niet op deze GPU (zoals RTX 20/30). "
                f"Teruggevallen op {ENCODER_OBS_IDS[chosen]}."
            )
            return chosen

        if supported is not None and explicit not in supported:
            fallback = next(
                (c for c in _auto_candidates_for_hardware(scan_result) if supported is None or c in supported),
                "x264",
            )
            warnings.append(
                f"Gekozen encoder '{explicit}' wordt door de scan van deze systeem niet als beschikbaar "
                f"gerapporteerd. Gekozen alternatief: {fallback} ({ENCODER_OBS_IDS[fallback]})."
            )
            return fallback

        # Vendor-check: NVENC zonder NVIDIA of AMF zonder AMD geeft een waarschuwing maar we houden het bij
        # respect voor keuze alleen als het in `supported` zit (hierboven al afgevangen indien `supported` bekend is).
        return explicit

    # Automatische selectie: kijk naar systeemprofiel en voorkeursencoder van dat niveau.
    vendors = [
        str(g.get("vendor", "")).upper()
        for g in gpus
        if isinstance(g, dict)
    ]
    family_hint = {
        "nvenc": "NVIDIA",
        "amf": "AMD",
        "qsv": "INTEL",
        "x264": "SOFTWARE",
    }

    candidates_ordered: List[str] = []
    preferred_default = level_default
    pref_family = (
        "nvenc" if preferred_default.startswith("nvenc")
        else "amf" if preferred_default.startswith("amf")
        else "qsv" if preferred_default.startswith("qsv")
        else "x264"
    )
    vendor_tag = family_hint[pref_family]

    # Als vendor_tag niet in machines GPU's zit maar wel andere hardware matchen:
    if vendor_tag != "SOFTWARE" and vendors and vendor_tag not in vendors:
        for vkey, vlist in VENDOR_ENCODER_PRIORITY.items():
            if vkey in vendors:
                candidates_ordered.extend(et.value for et in vlist)
    for et in VENDOR_ENCODER_PRIORITY.get(vendor_tag, []):
        candidates_ordered.append(et.value)
    # Vul aan met algemene prioriteiten
    for vlist in VENDOR_ENCODER_PRIORITY.values():
        for et in vlist:
            if et.value not in candidates_ordered:
                candidates_ordered.append(et.value)

    # Filter AV1 altijd uit automatische keuze behalve als expliciet gevraagd + hardware-check?
    # Automatisch kiezen we voor maximale compatibiliteit H.264/HEVC, dus AV1 niet in standaard-loop:
    auto_no_av1 = [c for c in candidates_ordered if c != "nvenc_av1"]
    chosen = None
    for c in auto_no_av1:
        if supported is None or c in supported:
            chosen = c
            break
    if chosen is None:
        chosen = "x264" if (supported is None or "x264" in supported) else supported[0]
    if chosen == "nvenc_av1" and not av1_allowed:
        chosen = "nvenc_h264" if (supported is None or "nvenc_h264" in supported) else "x264"
    return chosen


def explicit_fallback_vendor(scan_result: Dict[str, Any]) -> str:
    for c in _auto_candidates_for_hardware(scan_result):
        if c != "nvenc_av1":
            return c
    return "x264"


def _auto_candidates_for_hardware(scan_result: Dict[str, Any]) -> List[str]:
    supported = _infer_possible_encoders_from_scan(scan_result) or []
    out = []
    for c in (
        "nvenc_h264", "nvenc_hevc", "qsv_h264", "qsv_hevc", "amf_h264", "amf_hevc", "x264"
    ):
        if not supported or c in supported:
            out.append(c)
    return out or ["x264"]


def _resolution_tuple(value: Any, default: str) -> Tuple[str, int, int]:
    raw = str(value or default).lower().strip()
    try:
        w, h = utils.parse_resolution(raw)
    except ValueError:
        w, h = utils.parse_resolution(default)
    if w < 640 or h < 360 or w % 2 != 0 or h % 2 != 0:
        # Zorg voor even breedte/hoogte (vereiste voor 4:2:0 encoders)
        w = max(640, (w // 2) * 2)
        h = max(360, (h // 2) * 2)
    return f"{w}x{h}", w, h


def _build_encoder_block(
    encoder_key: str,
    level: ProfileLevel,
    out_w: int,
    out_h: int,
    fps: int,
    preferences: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Geeft (output_dict_velden, recordEncoder.json settings dict) terug.
    Bevat uitsluitend echte OBS-keys voor deze encoder.
    """
    obs_encoder_id = ENCODER_OBS_IDS[encoder_key]
    fam = encoder_family(encoder_key)
    level_key = level.value
    tier = dict(ENCODER_TIER_SETTINGS[fam][level_key])

    # Optionele kwaliteits-overrides uit voorkeuren
    if preferences.get("quality") is not None:
        try:
            q = float(preferences["quality"])
            # Standaard schaal: lager = betere kwaliteit (zoals CQP/CRF/ICQ)
            tier["cqp"] = int(round(q))
            tier["crf"] = int(round(q))
            tier["icq_quality"] = int(round(q))
        except (TypeError, ValueError):
            pass

    output_fields: Dict[str, Any] = {
        "encoder": encoder_key,
        "obs_encoder": obs_encoder_id,
        "preset": None,
        "profile": None,
        "keyint_sec": int(tier["keyint_sec"]),
        "rate_control": str(tier["rate_control"]),
        "cqp": None,
        "crf": None,
        "icq_quality": None,
        "bitrate": None,
    }

    es: Dict[str, Any] = {
        "keyint_sec": int(tier["keyint_sec"]),
    }

    pixels = out_w * out_h
    # Hoeveelheid 4K-equivalent pixels, voor bitrate schattingen bij CBR
    bitrate_factor = max(0.25, (pixels * fps) / (3840 * 2160 * 60))

    if fam == "nvenc":
        is_hevc = encoder_key == "nvenc_hevc"
        is_av1 = encoder_key == "nvenc_av1"
        cqp = int(tier["cqp"])
        if is_hevc:
            cqp = max(14, cqp - 1) if level in (ProfileLevel.ULTRA, ProfileLevel.HIGH) else cqp
        es["rate_control"] = "CQP"
        es["cqp"] = cqp
        es["preset"] = str(tier["preset"])
        es["profile"] = "main" if (is_hevc or is_av1) else "high"
        output_fields["cqp"] = cqp
        output_fields["preset"] = es["preset"]
        output_fields["profile"] = es["profile"]
        output_fields["estimated_bitrate_kbps"] = int((36000 if is_hevc else 52000 if not is_av1 else 42000) * bitrate_factor)
        output_fields["estimated_bitrate_kbps"] = int(output_fields["estimated_bitrate_kbps"] / 1000) * 1000
        return output_fields, es

    if fam == "amf":
        is_hevc = encoder_key == "amf_hevc"
        cqp = int(tier["cqp"])
        es["rate_control"] = "CQP"
        es["cqp"] = cqp
        es["preset"] = str(tier["preset"])
        if not is_hevc:
            es["profile"] = "high"
        output_fields["cqp"] = cqp
        output_fields["preset"] = es["preset"]
        output_fields["profile"] = es.get("profile")
        output_fields["estimated_bitrate_kbps"] = int((44000 if is_hevc else 56000) * bitrate_factor / 1000) * 1000
        return output_fields, es

    if fam == "qsv":
        is_hevc = encoder_key == "qsv_hevc"
        icq = int(tier["icq_quality"])
        es["rate_control"] = "ICQ"
        es["icq_quality"] = icq
        es["target_usage"] = str(tier["target_usage"])
        es["profile"] = "main" if is_hevc else "high"
        # Let op: GEEN 'preset' in QSV recordEncoder.json!
        output_fields["icq_quality"] = icq
        output_fields["preset"] = None
        output_fields["profile"] = es["profile"]
        output_fields["estimated_bitrate_kbps"] = int((44000 if is_hevc else 52000) * bitrate_factor / 1000) * 1000
        return output_fields, es

    # x264
    crf = int(tier["crf"])
    preset = str(tier["preset"])
    if level in (ProfileLevel.ULTRA, ProfileLevel.HIGH, ProfileLevel.MEDIUM) and preset not in ("veryfast", "faster"):
        preset = "veryfast"
    es["rate_control"] = "CRF"
    es["crf"] = crf
    es["preset"] = preset
    es["profile"] = "high"
    output_fields["crf"] = crf
    output_fields["preset"] = preset
    output_fields["profile"] = "high"
    # Schatting van bitrate op basis van crf en preset (grof, alleen voor GB/u raming)
    base_mbps = 22.0
    base_mbps *= math.pow(1.12, max(-8, min(12, (23 - crf))))
    if preset in ("superfast", "ultrafast"):
        base_mbps *= 1.25
    elif preset in ("faster", "fast"):
        base_mbps *= 0.92
    output_fields["estimated_bitrate_kbps"] = int(base_mbps * 1000 * bitrate_factor / 100) * 100
    return output_fields, es


def determine_settings(
    system_info: Dict[str, Any],
    user_preferences: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Bepaal geoptimaliseerde OBS-instellingen op basis van scan en gebruikerskeuzes.

    Output is volledig JSON-serialiseerbaar en bevat zowel UI-velden (`cqp`, `crf`,
    `icq_quality`, `obs_encoder`) als `output['encoder_settings']` die exact in
    `recordEncoder.json` geschreven worden.
    """
    system_info = system_info if isinstance(system_info, dict) else {}
    preferences = user_preferences if isinstance(user_preferences, dict) else {}
    warnings: List[str] = []

    level = resolve_profile_level(system_info, preferences)
    base = copy.deepcopy(PROFILE_SETTINGS[level])

    # Basis- en uitvoerresolutie
    base_res_str, base_w, base_h = _resolution_tuple(base["video"]["base_res"], "3840x2160")
    target_res_input = preferences.get("target_resolution") or preferences.get("output_resolution")
    out_res_str, out_w, out_h = _resolution_tuple(target_res_input or base["video"]["output_res"], base_res_str)

    # Als de gebruiker expliciet een target_resolution kiest terwijl het profiel een groter canvas had:
    # hou base_res op minstens gelijke resolutie (canvas >= output).
    if (out_w > base_w) or (out_h > base_h):
        base_w, base_h = out_w, out_h
        base_res_str = f"{base_w}x{base_h}"

    # FPS
    fps = int(base["video"]["fps"])
    if preferences.get("target_fps") is not None:
        try:
            req_fps = int(preferences["target_fps"])
            if 1 <= req_fps <= 240:
                fps = req_fps
            else:
                warnings.append(f"Gevraagde FPS {req_fps} buiten bereik (1-240), {fps} FPS gebruikt.")
        except (TypeError, ValueError):
            warnings.append(f"Ongeldige FPS-waarde '{preferences.get('target_fps')}' genegeerd.")

    # Scale filter (lowercase zoals OBS ScaleType verwacht)
    downscale_filter = str(base["video"]["downscale_filter"]).lower()
    if base_res_str != out_res_str:
        downscale_filter = "lanczos" if level in (ProfileLevel.ULTRA, ProfileLevel.HIGH, ProfileLevel.MEDIUM, ProfileLevel.LOW) else "bicubic"
    if downscale_filter not in VALID_SCALE_FILTERS:
        downscale_filter = "lanczos"

    # Encoder keuze en encoder_keys
    encoder_key = _select_encoder(level, system_info, preferences, warnings)
    obs_id = ENCODER_OBS_IDS[encoder_key]

    # Extra sanity-check voor NVENC AV1 op niet-ondersteunde GPU (ook bij automatisch pad)
    if encoder_key == "nvenc_av1":
        gpus = system_info.get("gpus") if isinstance(system_info.get("gpus"), list) else []
        if not utils.supports_nvenc_av1(gpus):
            encoder_key = "nvenc_h264"
            obs_id = ENCODER_OBS_IDS[encoder_key]
            warnings.append(
                "NVENC AV1 is beperkt tot RTX 40-serie en RTX 50-serie; automatisch NVENC H.264 gekozen."
            )

    out_fields, encoder_settings = _build_encoder_block(
        encoder_key, level, out_w, out_h, fps, preferences
    )

    # Opname-formaat: mkv standaard (veilig bij crash en ondersteunt meerdere audios!).
    fmt = str(preferences.get("record_format") or base["output"].get("format") or "mkv").strip().lower()
    if fmt not in VALID_OBS_REC_FORMATS:
        warnings.append(f"Onbekend opnameformaat '{fmt}'; Matroska (.mkv) gebruikt.")
        fmt = "mkv"
    if fmt in ("mp4", "mov"):
        warnings.append(
            f"Gekozen container '{fmt.upper()}' kan bij een crash niet-afspeelbaar zijn en ondersteunt "
            "geen losse meerdere sporen zoals MKV (editor-compatibiliteit is anders); MKV is de aanbevolen keuze."
        )
    if fmt == "flv":
        warnings.append(
            "FLV kan maar 1 audiospoor opnemen (OBS gebruikt dan FLVTrack i.p.v. RecTracks). "
            "Bij toepassen worden microfoon en systeemgeluid samen op spoor 1 (FLVTrack=1) gemengd. "
            "Gebruik MKV voor 3 aparte sporen."
        )

    # Audio-voorkeuren: standaard uit opgeslagen voorkeuren, overschreven door `user_preferences['audio']`
    # of losse sleutels `include_mix` / `track_names`.
    from . import audio_setup

    saved_audio = audio_setup.load_audio_preferences()
    audio_overrides: Dict[str, Any] = {}
    if isinstance(preferences.get("audio"), dict):
        audio_overrides.update(preferences["audio"])
    for k in ("include_mix", "track_names", "sample_rate", "channels"):
        if k in preferences and preferences[k] is not None:
            audio_overrides[k] = preferences[k]

    audio_cfg = build_audio_settings(base=saved_audio, overrides=audio_overrides)

    # Geschatte bestandsgrootte per uur (GB) op basis van daadwerkelijke bitrate (kbps)
    est_bitrate_kbps = int(out_fields["estimated_bitrate_kbps"])
    est_gb_per_hour = round(est_bitrate_kbps * 3600 / 8 / 1_000_000, 1)

    profile_notes = {
        ProfileLevel.ULTRA: "Ultra — topklasse GPU, 4K60 met hoge beeldkwaliteit",
        ProfileLevel.HIGH: "High — krachtige dedicated GPU, 4K60",
        ProfileLevel.MEDIUM: "Medium — mainstream dedicated GPU, 4K60 met gebalanceerde kwaliteit",
        ProfileLevel.LOW: "Low — lichte dedicated GPU, 4K30 om drops te beperken",
        ProfileLevel.IGPU: "iGPU — geïntegreerde grafische chip, 1440p30 uitvoer via QSV",
        ProfileLevel.SOFTWARE: "Software — CPU (x264), 1080p30 om frame-drops te voorkomen",
    }[level]

    if level == ProfileLevel.SOFTWARE and encoder_key != "x264":
        # Profiel 'software' aangepast via voorkeur of hardware aanwezig: beschrijving kloppend houden
        profile_notes = f"Aangepast software-profiel — {obs_id}"

    settings: Dict[str, Any] = {
        "profile": level.value,
        "profile_label": profile_notes,
        "description": profile_notes,
        "video": {
            "base_res": base_res_str,
            "output_res": out_res_str,
            "fps": fps,
            "downscale_filter": downscale_filter,
            "color_space": "rec709",
            "color_range": "partial",
        },
        "output": {
            **out_fields,
            "format": fmt,
            # Volledige platte mapping die rechtstreeks in recordEncoder.json kan!
            "encoder_settings": encoder_settings,
        },
        "audio": {
            **audio_cfg,
            "channel_setup": "Mono" if audio_cfg["channels"] == 1 else "Stereo",
        },
        "estimated_size_gb_per_hour": est_gb_per_hour,
        "warnings": warnings,
    }

    logger.info(
        "Geoptimaliseerde instellingen bepaald: level=%s, obs_encoder=%s, out=%s, fps=%d",
        level.value, obs_id, out_res_str, fps,
    )
    return settings


def generate_settings_summary(settings: Dict[str, Any]) -> str:
    """Genereer een leesbare Nederlandstalige samenvatting van de instellingen."""
    video = settings.get("video", {})
    output = settings.get("output", {})
    audio = settings.get("audio", {})
    audio_norm = build_audio_settings(base=audio)

    lines = [
        "-" * 64,
        f"Profiel niveau : {settings.get('profile_label', settings.get('profile', 'Onbekend'))}",
        f"Basis (canvas) : {video.get('base_res')}",
        f"Opname-resolutie: {video.get('output_res')} @ {video.get('fps')} FPS",
        f"Schaalfilter   : {video.get('downscale_filter')}",
        f"Encoder (OBS)  : {output.get('obs_encoder')} ({output.get('encoder')})",
        f"Rate control   : {output.get('rate_control')}",
    ]
    rc = str(output.get("rate_control", "")).upper()
    if rc == "CQP":
        lines.append(f"Kwaliteit (CQP): {output.get('cqp')} (lager = beter)")
    elif rc == "CRF":
        lines.append(f"Kwaliteit (CRF): {output.get('crf')} (lager = beter)")
    elif rc == "ICQ":
        lines.append(f"Kwaliteit (ICQ): {output.get('icq_quality')} (lager = beter)")
    if output.get("preset"):
        lines.append(f"Preset         : {output.get('preset')}")
    elif str(output.get("encoder", "")).startswith("qsv"):
        lines.append("Preset         : n.v.t. bij QSV (target_usage wordt via encoder_settings gezet)")
    if output.get("profile"):
        lines.append(f"H.264/HEVC profile: {output.get('profile')}")
    lines.append(f"Keyframe (s)   : {output.get('keyint_sec')}")
    lines.append(f"Container      : .{output.get('format', 'mkv')} (opgeslagen in basic.ini [AdvOut] RecFormat2)")
    lines.append(f"Geschatte grootte: ~{settings.get('estimated_size_gb_per_hour', '?')} GB per uur opname")
    lines.append("-" * 64)
    lines.append(
        f"Audio          : {audio_norm['sample_rate']} Hz, "
        f"{'Stereo' if audio_norm['channels'] == 2 else 'Mono'}, "
        f"{audio_norm['num_tracks']} sporen opgenomen (RecTracks={audio_norm['rec_tracks']})"
    )
    for i in range(audio_norm["num_tracks"]):
        label = (
            audio_norm["track_names"][i]
            if i < len(audio_norm["track_names"])
            else f"Spoor {i + 1}"
        )
        lines.append(f"  Spoor {i + 1}: {label}")
    if audio_norm.get("routing") is not None:
        lines.append(
            "  Routing: "
            + ", ".join(
                f"{kind}={mask}"
                for kind, mask in (
                    ("game", audio_norm["desktop_mixers"]),
                    ("mic", audio_norm["mic_mixers"]),
                    ("discord", audio_norm.get("discord_mixers", 0)),
                )
            )
        )
    elif audio_norm["include_mix"]:
        lines.append(f"  Mixbron-routing: mic mixers={audio_norm['mic_mixers']}, systeem mixers={audio_norm['desktop_mixers']}")

    warnings = settings.get("warnings") or []
    if warnings:
        lines.append("-" * 64)
        lines.append("Opmerkingen / waarschuwingen:")
        for w in warnings:
            lines.append(f"  - {w}")

    return "\n".join(lines)


def validate_settings(settings: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Controleer of de gegenereerde instellingen compleet en consistent zijn voor OBS."""
    errors: List[str] = []
    if not isinstance(settings, dict):
        return False, ["Settings moeten een dictionary zijn"]

    video = settings.get("video")
    if not isinstance(video, dict):
        errors.append("Ontbrekende sectie 'video'")
        video = {}
    for key in ("base_res", "output_res"):
        val = video.get(key)
        if not isinstance(val, str):
            errors.append(f"video.{key} ontbreekt of is geen string")
            continue
        try:
            w, h = utils.parse_resolution(val)
            if w <= 0 or h <= 0 or w % 2 != 0 or h % 2 != 0:
                errors.append(f"{key} moet even breedte/hoogte > 0 hebben: {val}")
        except ValueError as e:
            errors.append(f"Ongeldige {key}: {e}")

    fps = video.get("fps")
    if not isinstance(fps, int) or isinstance(fps, bool) or not (1 <= fps <= 240):
        errors.append(f"Ongeldige FPS: {fps} (verwacht integer 1-240)")

    filt = video.get("downscale_filter", "lanczos")
    if filt != str(filt).lower() or str(filt).lower() not in VALID_SCALE_FILTERS:
        errors.append(f"Ongeldige downscale_filter: {filt} (verwacht lowercase uit {VALID_SCALE_FILTERS})")

    output = settings.get("output")
    if not isinstance(output, dict):
        errors.append("Ontbrekende sectie 'output'")
        output = {}

    enc_key = output.get("encoder")
    obs_enc = output.get("obs_encoder")
    if enc_key not in ENCODER_OBS_IDS:
        errors.append(f"Onbekende interne encoder sleutel: {enc_key}")
    if obs_enc not in ENCODER_OBS_IDS.values():
        errors.append(f"Ongeldig OBS encoder ID: {obs_enc}")
    elif ENCODER_OBS_IDS.get(str(enc_key)) != obs_enc:
        errors.append(f"Encoder '{enc_key}' en OBS ID '{obs_enc}' horen niet bij elkaar")

    rc = str(output.get("rate_control", "")).upper()
    if rc == "CQP" and not isinstance(output.get("cqp"), int):
        errors.append("CQP rate_control vereist een integer cqp waarde")
    if rc == "CRF":
        crf = output.get("crf")
        if not isinstance(crf, int) or isinstance(crf, bool) or not (0 <= crf <= 51):
            errors.append("CRF rate_control vereist een integer crf tussen 0 en 51")
        if isinstance(output.get("cqp"), int):
            errors.append("CRF encoder mag geen CQP parameter gebruiken in output")
    if rc == "ICQ":
        icq = output.get("icq_quality")
        if not isinstance(icq, int) or isinstance(icq, bool) or not (1 <= icq <= 51):
            errors.append("ICQ rate_control vereist icq_quality tussen 1 en 51")

    fmt = str(output.get("format", "mkv")).lower()
    if fmt not in VALID_OBS_REC_FORMATS:
        errors.append(f"Ongeldig opnameformaat voor RecFormat2: {fmt}")

    es = output.get("encoder_settings")
    if not isinstance(es, dict) or not es:
        errors.append("output.encoder_settings ontbreekt (wordt naar recordEncoder.json geschreven)")
    else:
        # Controleer encoder-consistentie van de recordEncoder dict
        if "x264" in str(obs_enc) or obs_enc == "obs_x264":
            if "crf" not in es or "cqp" in es:
                errors.append("x264 encoder_settings moet 'crf' bevatten en geen 'cqp'")
        if obs_enc == "obs_qsv11_v2" or obs_enc == "obs_qsv11_hevc":
            if "preset" in es:
                errors.append("QSV encoder_settings mag geen 'preset' key bevatten")
        if obs_enc == "h265_texture_amf":
            if "profile" in es:
                errors.append("AMF HEVC (h265_texture_amf) mag geen H.264 'profile' key bevatten")
        if obs_enc == "obs_nvenc_av1_tex":
            if es.get("profile") != "main":
                errors.append("NVENC AV1 vereist profile='main'")

    audio = settings.get("audio")
    if not isinstance(audio, dict):
        errors.append("Ontbrekende sectie 'audio'")
    else:
        from .audio_setup import validate_audio_tracks

        ok_a, err_a = validate_audio_tracks(audio)
        if not ok_a:
            errors.extend(err_a)

    return len(errors) == 0, errors
