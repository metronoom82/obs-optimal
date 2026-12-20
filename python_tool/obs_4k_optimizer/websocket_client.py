"""
OBS WebSocket client voor OBS 4K Optimizer.

Biedt live communicatie met OBS Studio via de WebSocket API,
zodat instellingen toegepast kunnen worden zonder OBS te herstarten.
"""

from typing import Dict, Optional, List, Any
from pathlib import Path

from constants import OBS_WEBSOCKET_DEFAULT_HOST, OBS_WEBSOCKET_DEFAULT_PORT, OBS_WEBSOCKET_TIMEOUT
from logger import get_logger

logger = get_logger()


class OBSWebSocketError(Exception):
    """Custom exception voor WebSocket-fouten."""
    pass


class OBSWebSocketClient:
    """
    Client voor OBS WebSocket communicatie.
    
    Vereist:
    - obsws-python >= 1.5.0
    - OBS WebSocket server ingeschakeld (Extra > WebSocket-server instellingen)
    """
    
    def __init__(
        self,
        host: str = OBS_WEBSOCKET_DEFAULT_HOST,
        port: int = OBS_WEBSOCKET_DEFAULT_PORT,
        password: str = "",
    ):
        """
        Initialiseer de WebSocket client.
        
        Args:
            host: Hostnaam of IP-adres van OBS
            port: WebSocket poort
            password: WebSocket wachtwoord (indien geconfigureerd)
        """
        self.host = host
        self.port = port
        self.password = password
        self._client = None
        self._connected = False
    
    def connect(self) -> bool:
        """
        Verbind met de OBS WebSocket server.
        
        Returns:
            True als verbinding succesvol was
            
        Raises:
            OBSWebSocketError: Als obsws-python niet geïnstalleerd is
        """
        if self._connected:
            logger.debug("Al verbonden met OBS WebSocket")
            return True
        
        try:
            import obsws_python as obs
            
            logger.info(f"Verbinden met OBS WebSocket: {self.host}:{self.port}")
            self._client = obs.ReqClient(
                host=self.host,
                port=self.port,
                password=self.password,
                timeout=OBS_WEBSOCKET_TIMEOUT,
            )
            self._connected = True
            logger.info("Verbonden met OBS WebSocket")
            return True
            
        except ImportError:
            error_msg = (
                "obsws-python is niet geïnstalleerd. "
                "Installeer met: pip install obsws-python"
            )
            logger.error(error_msg)
            raise OBSWebSocketError(error_msg)
            
        except Exception as e:
            error_msg = f"WebSocket verbinding mislukt: {e}"
            logger.error(error_msg)
            self._connected = False
            return False
    
    def is_connected(self) -> bool:
        """
        Controleer of er een actieve verbinding is.
        
        Returns:
            True als verbonden
        """
        return self._connected and self._client is not None
    
    def disconnect(self) -> None:
        """Verbreek de WebSocket-verbinding."""
        if self._client:
            try:
                self._client.disconnect()
                logger.info("WebSocket verbinding verbroken")
            except Exception as e:
                logger.debug(f"Fout bij verbreken verbinding: {e}")
            finally:
                self._client = None
                self._connected = False
    
    def get_version(self) -> Optional[Dict]:
        """
        Haal OBS-versie informatie op.
        
        Returns:
            Dictionary met versie-informatie, of None bij fout
        """
        if not self.is_connected():
            return None
        
        try:
            response = self._client.get_version()
            return {
                "obs_version": response.obs_version,
                "platform": response.platform,
                "supported_image_formats": list(response.supported_image_formats),
            }
        except Exception as e:
            logger.error(f"Kon versie niet ophalen: {e}")
            return None
    
    def get_video_settings(self) -> Optional[Dict]:
        """
        Haal huidige video-instellingen op.
        
        Returns:
            Dictionary met video-instellingen, of None bij fout
        """
        if not self.is_connected():
            return None
        
        try:
            response = self._client.get_video_settings()
            return {
                "base_width": response.base_width,
                "base_height": response.base_height,
                "output_width": response.output_width,
                "output_height": response.output_height,
                "fps_numerator": response.fps_numerator,
                "fps_denominator": response.fps_denominator,
            }
        except Exception as e:
            logger.error(f"Kon video-instellingen niet ophalen: {e}")
            return None
    
    def set_video_settings(
        self,
        base_width: int = 3840,
        base_height: int = 2160,
        output_width: int = 3840,
        output_height: int = 2160,
        fps_num: int = 60,
        fps_den: int = 1,
    ) -> bool:
        """
        Pas video-instellingen aan.
        
        Args:
            base_width: Basisresolutie breedte
            base_height: Basisresolutie hoogte
            output_width: Outputresolutie breedte
            output_height: Outputresolutie hoogte
            fps_num: FPS teller
            fps_den: FPS noemer
            
        Returns:
            True als succesvol
        """
        if not self.is_connected():
            return False
        
        try:
            self._client.set_video_settings(
                base_width=base_width,
                base_height=base_height,
                output_width=output_width,
                output_height=output_height,
                fps_numerator=fps_num,
                fps_denominator=fps_den,
            )
            logger.info(
                f"Video-instellingen aangepast: "
                f"{output_width}x{output_height}@{fps_num}/{fps_den}"
            )
            return True
            
        except Exception as e:
            logger.error(f"Video-instellingen aanpassen mislukt: {e}")
            return False
    
    def get_record_settings(self) -> Optional[Dict]:
        """
        Haal huidige opname-instellingen op.
        
        Returns:
            Dictionary met opname-instellingen, of None bij fout
        """
        if not self.is_connected():
            return None
        
        try:
            # Gebruik GetRecordDirectory als workaround
            response = self._client.get_record_directory()
            return {
                "record_directory": response.record_directory,
            }
        except Exception as e:
            logger.error(f"Kon opname-instellingen niet ophalen: {e}")
            return None
    
    def set_record_settings(self, settings: Dict) -> bool:
        """
        Pas opname-instellingen aan.
        
        Let op: De WebSocket API biedt beperkte mogelijkheden
        voor het aanpassen van encoder-instellingen. De meeste
        instellingen moeten via de config-bestanden geschreven worden.
        
        Args:
            settings: Instellingen-dictionary
            
        Returns:
            True als succesvol
        """
        if not self.is_connected():
            return False
        
        try:
            # Stel opname-map in indien opgegeven
            if "record_directory" in settings:
                self._client.set_record_directory(
                    settings["record_directory"]
                )
            
            logger.info("Opname-instellingen aangepast via WebSocket")
            return True
            
        except Exception as e:
            logger.error(f"Opname-instellingen aanpassen mislukt: {e}")
            return False
    
    def get_stream_settings(self) -> Optional[Dict]:
        """
        Haal huidige streaming-instellingen op.
        
        Returns:
            Dictionary met streaming-instellingen, of None bij fout
        """
        if not self.is_connected():
            return None
        
        try:
            response = self._client.get_stream_service_settings()
            return {
                "stream_service_settings": response.stream_service_settings,
                "type": response.type,
            }
        except Exception as e:
            logger.error(f"Kon stream-instellingen niet ophalen: {e}")
            return None
    
    def start_recording(self) -> bool:
        """
        Start opname.
        
        Returns:
            True als succesvol
        """
        if not self.is_connected():
            return False
        
        try:
            self._client.start_record()
            logger.info("Opname gestart")
            return True
            
        except Exception as e:
            logger.error(f"Starten opname mislukt: {e}")
            return False
    
    def stop_recording(self) -> bool:
        """
        Stop opname.
        
        Returns:
            True als succesvol
        """
        if not self.is_connected():
            return False
        
        try:
            response = self._client.stop_record()
            logger.info(f"Opname gestopt. Bestand: {getattr(response, 'output_path', 'onbekend')}")
            return True
            
        except Exception as e:
            logger.error(f"Stoppen opname mislukt: {e}")
            return False
    
    def toggle_recording(self) -> bool:
        """
        Toggle opname (start als gestopt, stop als actief).
        
        Returns:
            True als succesvol
        """
        if not self.is_connected():
            return False
        
        try:
            self._client.toggle_record()
            logger.info("Opname getoggled")
            return True
            
        except Exception as e:
            logger.error(f"Toggle opname mislukt: {e}")
            return False
    
    def get_recording_status(self) -> Optional[Dict]:
        """
        Haal opname-status op.
        
        Returns:
            Dictionary met status, of None bij fout
        """
        if not self.is_connected():
            return None
        
        try:
            response = self._client.get_record_status()
            return {
                "is_recording": response.output_active,
                "is_paused": getattr(response, "output_paused", False),
                "record_timecode": getattr(response, "output_timecode", None),
                "record_duration": getattr(response, "output_duration", 0),
            }
        except Exception as e:
            logger.error(f"Kon opname-status niet ophalen: {e}")
            return None
    
    def get_scene_list(self) -> Optional[List[Dict]]:
        """
        Haal lijst van scenes op.
        
        Returns:
            Lijst van scenes, of None bij fout
        """
        if not self.is_connected():
            return None
        
        try:
            response = self._client.get_scene_list()
            scenes = []
            for scene in response.scenes:
                scenes.append({
                    "name": scene["sceneName"],
                    "index": scene["sceneIndex"],
                })
            return scenes
            
        except Exception as e:
            logger.error(f"Kon scene-lijst niet ophalen: {e}")
            return None
    
    def get_current_scene(self) -> Optional[str]:
        """
        Haal naam van huidige scene op.
        
        Returns:
            Scene-naam, of None bij fout
        """
        if not self.is_connected():
            return None
        
        try:
            response = self._client.get_current_program_scene()
            return response.current_program_scene_name
            
        except Exception as e:
            logger.error(f"Kon huidige scene niet ophalen: {e}")
            return None
    
    def set_current_scene(self, scene_name: str) -> bool:
        """
        Wissel naar een andere scene.
        
        Args:
            scene_name: Naam van de scene
            
        Returns:
            True als succesvol
        """
        if not self.is_connected():
            return False
        
        try:
            self._client.set_current_program_scene(scene_name)
            logger.info(f"Scene gewisseld naar: {scene_name}")
            return True
            
        except Exception as e:
            logger.error(f"Scene wisselen mislukt: {e}")
            return False
    
    def __enter__(self):
        """Context manager - verbind bij binnengaan."""
        self.connect()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager - verbreek bij verlaten."""
        self.disconnect()


def apply_settings_via_websocket(settings: Dict, password: str = "") -> Dict:
    """
    Pas instellingen toe via WebSocket als OBS actief is.
    
    Dit is een convenience-functie die alle instellingen
    in een keer toepast via de WebSocket API.
    
    Args:
        settings: Instellingen-dictionary
        password: WebSocket wachtwoord
        
    Returns:
        Resultaat dictionary:
            - success: Of alle stappen succesvol waren
            - steps: Dict met status per stap
            - errors: Lijst van foutmeldingen
    """
    result = {
        "success": False,
        "steps": {},
        "errors": [],
    }
    
    try:
        with OBSWebSocketClient(password=password) as client:
            if not client.is_connected():
                result["errors"].append("Kon niet verbinden met OBS WebSocket")
                return result
            
            # Video-instellingen
            video = settings.get("video", {})
            base_res = video.get("base_res", "3840x2160")
            output_res = video.get("output_res", "3840x2160")
            fps = video.get("fps", 60)
            
            try:
                base_w, base_h = map(int, base_res.split("x"))
                out_w, out_h = map(int, output_res.split("x"))
                
                if client.set_video_settings(
                    base_width=base_w,
                    base_height=base_h,
                    output_width=out_w,
                    output_height=out_h,
                    fps_num=fps,
                    fps_den=1,
                ):
                    result["steps"]["video"] = True
                else:
                    result["steps"]["video"] = False
                    result["errors"].append("Video-instellingen via WebSocket mislukt")
            except Exception as e:
                result["steps"]["video"] = False
                result["errors"].append(f"Video-instellingen fout: {e}")
            
            # Opname-instellingen
            output = settings.get("output", {})
            if client.set_record_settings({
                "record_directory": output.get("record_directory", ""),
            }):
                result["steps"]["record"] = True
            else:
                result["steps"]["record"] = False
            
            # Bepaal totaalresultaat
            result["success"] = all(result["steps"].values())
            
    except OBSWebSocketError as e:
        result["errors"].append(str(e))
        logger.error(f"WebSocket fout: {e}")
    
    except Exception as e:
        result["errors"].append(f"Onverwachte fout: {e}")
        logger.error(f"WebSocket toepassing mislukt: {e}")
    
    return result


def test_websocket_connection(
    host: str = OBS_WEBSOCKET_DEFAULT_HOST,
    port: int = OBS_WEBSOCKET_DEFAULT_PORT,
    password: str = "",
) -> bool:
    """
    Test of OBS WebSocket beschikbaar is.
    
    Args:
        host: WebSocket host
        port: WebSocket poort
        password: WebSocket wachtwoord
        
    Returns:
        True als verbinding mogelijk is
    """
    try:
        client = OBSWebSocketClient(host=host, port=port, password=password)
        connected = client.connect()
        if connected:
            version = client.get_version()
            logger.info(f"OBS WebSocket beschikbaar: {version}")
            client.disconnect()
        return connected
        
    except OBSWebSocketError:
        return False
    except Exception as e:
        logger.debug(f"WebSocket test mislukt: {e}")
        return False
