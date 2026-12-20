"""
Robuuste OBS WebSocket client voor OBS 4K Optimizer (op basis van obsws-python).

BELANGRIJK ONTWERP:
- Importeert NOOIT `obsws_python.model` (dat module-pad bestaat niet in obsws-python;
  obsws-python gebruikt dynamische dataclasses via `obsws_python.util.as_dataclass`).
- WebSocket is UITSLUITEND een optionele aanvulling (bv. voor het testen van de verbinding
  terwijl OBS al draait, of voor live-profielcontroles).
- `config_writer.apply_all_settings` schrijft uitsluitend bestanden en hangt NOOIT af
  van WebSocket. Alle methoden vangen uitzonderingen af en geven `None`/`False` terug.

Gebruikte obsws-python API (obsws-python >= 1.6):
- `obsws_python.ReqClient(host=..., port=..., password=..., timeout=...)`
- `client.send("GetVideoSettings", {}, raw=True)` geeft platte camelCase responseData
  dictionary terug zonder snake_case-vertaling (`raw=True`), en `client.send("...")`
  zonder `raw=True` geeft een response-object met snake_case attributen of een dict.
- Voor SetProfileParameter: `set_profile_parameter(category, name, value)` -> in OBS
  v5 protocol heet de payload `parameterCategory`, `parameterName`, `parameterValue`,
  maar de wrapper `client.set_profile_parameter(category=..., name=..., value=...)` staat
  in oudere versies afwijkend; daarom gebruiken we `client.send("SetProfileParameter", ...)`
  met expliciete protocol-veldnamen, of controleren we beide methoden. Zie `_send_request`.
"""

from typing import Any, Dict, List, Optional

from .constants import (
    OBS_WEBSOCKET_DEFAULT_HOST,
    OBS_WEBSOCKET_DEFAULT_PORT,
    OBS_WEBSOCKET_TIMEOUT,
)
from .logger import get_logger

logger = get_logger()


class OBSWebSocketError(Exception):
    """Custom exception voor optionele WebSocket-fouten."""


class OBSWebSocketClient:
    """
    Defensieve client voor OBS WebSocket v5. Verbinding met OBS werkt alleen als
    OBS draait en Extra -> WebSocket-server ingesteld is; faalt netjes met False/None.
    """

    def __init__(
        self,
        host: str = OBS_WEBSOCKET_DEFAULT_HOST,
        port: int = OBS_WEBSOCKET_DEFAULT_PORT,
        password: str = "",
    ):
        self.host = host
        self.port = port
        self.password = password or ""
        self._client: Any = None
        self._connected = False

    def connect(self) -> bool:
        """Probeer verbinding te maken met OBS WebSocket. Geeft altijd True/False terug (nooit raise)."""
        if self.is_connected():
            return True
        try:
            import obsws_python as obs
        except ImportError:
            logger.warning("obsws-python is niet geinstalleerd; WebSocket-functionaliteit is uitgeschakeld.")
            self._connected = False
            return False

        try:
            client = obs.ReqClient(
                host=self.host,
                port=self.port,
                password=self.password,
                timeout=OBS_WEBSOCKET_TIMEOUT,
            )
            # Slaat de ReqClient op en voer een lichte identificatie uit om te bevestigen.
            try:
                version_data = self._send_with_client(client, "GetVersion")
                if version_data is None:
                    raise OBSWebSocketError("Geen antwoord van OBS WebSocket GetVersion ontvangen.")
            except Exception as check_err:
                # Sommige oudere OBS builds vereisen geen password-check; test `send` fallback al gelopen.
                logger.debug("Initiële GetVersion gaf een melding (gaan door met client): %s", check_err)

            self._client = client
            self._connected = True
            logger.info("WebSocket verbonden met OBS op %s:%s", self.host, self.port)
            return True
        except Exception as e:
            self._client = None
            self._connected = False
            logger.warning("Kon niet verbinden met OBS WebSocket op %s:%s (%s)", self.host, self.port, e)
            return False

    def is_connected(self) -> bool:
        return bool(self._connected and self._client is not None)

    def disconnect(self) -> None:
        if self._client is not None:
            try:
                self._client.disconnect()
            except Exception as e:
                logger.debug("Fout bij verbreken WebSocket: %s", e)
        self._client = None
        self._connected = False

    def _send_with_client(self, client: Any, request_type: str, data: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """Stuur een OBS WebSocket request via `client.send(..., raw=True)` (fallback naar `raw=False`)."""
        payload = data or {}
        try:
            resp = client.send(request_type, payload, raw=True)
        except TypeError:
            # Oude obsws-python versies zonder `raw` keyword
            try:
                resp = client.send(request_type, payload)
            except Exception as e:
                logger.debug("WebSocket request %s mislukt: %s", request_type, e)
                return None
        except Exception as e:
            logger.debug("WebSocket request %s mislukt: %s", request_type, e)
            return None
        return self._normalize_response(resp)

    @staticmethod
    def _normalize_response(resp: Any) -> Optional[Dict[str, Any]]:
        if resp is None:
            return {}
        if isinstance(resp, dict):
            return dict(resp)
        # obsws-python `as_dataclass` maakt snake_case attributen op een object;
        # __dict__ bevat die allemaal zonder verschepende attrs te verliezen.
        if hasattr(resp, "__dict__"):
            return {k: v for k, v in vars(resp).items() if not k.startswith("_")}
        try:
            from dataclasses import asdict, is_dataclass

            if is_dataclass(resp):
                return asdict(resp)
        except Exception:
            pass
        return {}

    def _send(self, request_type: str, data: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        if not self.is_connected():
            return None
        return self._send_with_client(self._client, request_type, data)

    # ------------------------------------------------------------------
    # Publieke hulpmethoden (geven None of dict terug, gooien geen exceptions)
    # ------------------------------------------------------------------

    def get_version(self) -> Optional[Dict[str, Any]]:
        return self._send("GetVersion")

    def get_video_settings(self) -> Optional[Dict[str, Any]]:
        """Geeft camelCase dict met o.a. baseWidth, baseHeight, outputWidth, outputHeight, fpsNumerator, fpsDenominator."""
        return self._send("GetVideoSettings")

    def set_video_settings(
        self,
        base_width: Optional[int] = None,
        base_height: Optional[int] = None,
        output_width: Optional[int] = None,
        output_height: Optional[int] = None,
        fps_numerator: Optional[int] = None,
        fps_denominator: int = 1,
    ) -> bool:
        payload: Dict[str, Any] = {}
        if base_width is not None:
            payload["baseWidth"] = int(base_width)
        if base_height is not None:
            payload["baseHeight"] = int(base_height)
        if output_width is not None:
            payload["outputWidth"] = int(output_width)
        if output_height is not None:
            payload["outputHeight"] = int(output_height)
        if fps_numerator is not None:
            payload["fpsNumerator"] = int(fps_numerator)
            payload["fpsDenominator"] = int(fps_denominator)
        if not payload:
            return False
        result = self._send("SetVideoSettings", payload)
        # OBS v5 SetVideoSettings geeft een lege response {} terug (of None bij RequestError)
        return result is not None

    def get_profile_parameter(self, category: str, name: str) -> Optional[str]:
        resp = self._send(
            "GetProfileParameter",
            {"parameterCategory": category, "parameterName": name},
        )
        if resp is None:
            return None
        return resp.get("parameterValue")

    def set_profile_parameter(self, category: str, name: str, value: Optional[str]) -> bool:
        payload: Dict[str, Any] = {"parameterCategory": category, "parameterName": name}
        if value is not None:
            payload["parameterValue"] = str(value)
        result = self._send("SetProfileParameter", payload)
        return result is not None

    def get_record_settings(self) -> Optional[Dict[str, Any]]:
        """Leest de relevante AdvOut [AdvOut] parameters via GetProfileParameter (beschikbaar in elk OBS)."""
        keys = ("RecFormat2", "RecEncoder", "RecType", "RecTracks")
        out: Dict[str, Any] = {}
        for k in keys:
            out[k] = self.get_profile_parameter("AdvOut", k)
        return out

    def set_record_settings(self, settings: Dict[str, Any]) -> bool:
        """Schrijf [AdvOut] parameters via SetProfileParameter naar het actieve OBS-profiel."""
        if not isinstance(settings, dict) or not settings:
            return False
        all_ok = True
        for k, v in settings.items():
            if v is None:
                continue
            if not self.set_profile_parameter("AdvOut", str(k), str(v)):
                all_ok = False
        return all_ok

    def get_scene_list(self) -> Optional[List[Dict[str, Any]]]:
        resp = self._send("GetSceneList")
        if resp is None:
            return None
        scenes = resp.get("scenes", [])
        return scenes if isinstance(scenes, list) else []

    def get_current_scene(self) -> Optional[str]:
        resp = self._send("GetCurrentProgramScene")
        if resp is None:
            return None
        return resp.get("currentProgramSceneName") or resp.get("sceneName")

    def set_current_scene(self, scene_name: str) -> bool:
        return self._send("SetCurrentProgramScene", {"sceneName": scene_name}) is not None

    def start_recording(self) -> bool:
        return self._send("StartRecord") is not None

    def stop_recording(self) -> bool:
        return self._send("StopRecord") is not None

    def toggle_recording(self) -> bool:
        return self._send("ToggleRecord") is not None

    def get_recording_status(self) -> Optional[Dict[str, Any]]:
        return self._send("GetRecordStatus")

    def get_record_directory(self) -> Optional[str]:
        resp = self._send("GetRecordDirectory")
        if resp is None:
            return None
        return resp.get("recordDirectory")

    def __enter__(self) -> "OBSWebSocketClient":
        self.connect()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.disconnect()


def apply_settings_via_websocket(
    settings: Dict[str, Any],
    password: str = "",
    port: int = OBS_WEBSOCKET_DEFAULT_PORT,
) -> Dict[str, Any]:
    """
    Optionele live-toepassing via WebSocket voor als OBS draait.
    Gooit NOOIT een uitzondering; geeft altijd een dict met `success` terug.
    """
    client = OBSWebSocketClient(password=password, port=port)
    try:
        if not client.connect():
            return {
                "success": False,
                "connected": False,
                "applied": [],
                "errors": [
                    "Kon niet verbinden met OBS WebSocket. Let op: OBS Studio WebSocket gebruiken is alleen "
                    "nodig bij een al draaiend OBS; onze hoofdweg schrijft bestanden wanneer OBS is gesloten."
                ],
            }

        applied: List[str] = []
        errors: List[str] = []
        vid = settings.get("video", {}) if isinstance(settings, dict) else {}
        base_w, base_h = utils_parse_res(vid.get("base_res", "3840x2160"))
        out_w, out_h = utils_parse_res(vid.get("output_res", vid.get("base_res", "3840x2160")))
        fps = int(vid.get("fps", 60))

        if client.set_video_settings(
            base_width=base_w,
            base_height=base_h,
            output_width=out_w,
            output_height=out_h,
            fps_numerator=fps,
            fps_denominator=1,
        ):
            applied.append("video")
        else:
            errors.append("SetVideoSettings via WebSocket niet bevestigd.")

        out = settings.get("output", {}) if isinstance(settings, dict) else {}
        advout_map: Dict[str, str] = {}
        if out.get("obs_encoder"):
            advout_map["RecEncoder"] = str(out["obs_encoder"])
        if out.get("format"):
            advout_map["RecFormat2"] = str(out["format"])
        audio = settings.get("audio", {}) if isinstance(settings, dict) else {}
        if "rec_tracks" in audio and audio["rec_tracks"] is not None:
            advout_map["RecTracks"] = str(int(audio["rec_tracks"]))

        for k, v in advout_map.items():
            if client.set_profile_parameter("AdvOut", k, v):
                applied.append(f"AdvOut.{k}")
            else:
                errors.append(f"SetProfileParameter AdvOut.{k} niet bevestigd.")

        return {
            "success": len(errors) == 0,
            "connected": True,
            "applied": applied,
            "errors": errors,
        }
    except Exception as e:
        logger.warning("WebSocket toepassen afgebroken door uitzondering (genegeerd): %s", e)
        return {
            "success": False,
            "connected": False,
            "applied": [],
            "errors": [f"WebSocket-fout (niet blokkerend): {e}"],
        }
    finally:
        client.disconnect()


def utils_parse_res(value: Any):
    try:
        from .utils import parse_resolution

        return parse_resolution(str(value))
    except Exception:
        return 1920, 1080


def test_websocket_connection(
    password: str = "",
    host: str = OBS_WEBSOCKET_DEFAULT_HOST,
    port: int = OBS_WEBSOCKET_DEFAULT_PORT,
) -> Dict[str, Any]:
    """Test of OBS WebSocket bereikbaar is; retourneert altijd een informatief dict."""
    client = OBSWebSocketClient(host=host, port=port, password=password)
    try:
        ok = client.connect()
        if not ok:
            return {
                "success": False,
                "connected": False,
                "message": (
                    f"Geen WebSocket-verbinding op {host}:{port}. Dit is optioneel: "
                    "alle configuratie via het dashboard en CLI werkt zonder WebSocket "
                    "(schrijven naar bestanden gebeurt wanneer OBS gesloten is)."
                ),
            }
        version = client.get_version() or {}
        return {
            "success": True,
            "connected": True,
            "obs_version": version.get("obsVersion"),
            "obs_web_socket_version": version.get("obsWebSocketVersion"),
            "message": "Verbonden met OBS Studio via WebSocket.",
        }
    finally:
        client.disconnect()
