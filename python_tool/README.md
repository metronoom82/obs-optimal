# OBS 4K Optimizer — Python-tool (`python_tool`)

Dit is het Python-package van de OBS 4K Optimizer. Voor de volledige uitleg en de Windows-stapvoorstapgids zie de **[hoofd-README in de root van de repository](../README.md)**.

## Kernarchitectuur

- `obs_4k_optimizer/scanner.py` — hardware- en OBS-detectie (`psutil`, optioneel `wmi`/`pywin32` op Windows, `GPUtil` optioneel). `dxdiag` draait alleen op Windows en maximaal één keer (gecachet). Scant hardware één keer per `full_system_scan()`.
- `obs_4k_optimizer/optimizer.py` — bepaalt instellingen op basis van scan en voorkeuren. Schrijft echte OBS-encoder-ID's (`obs_nvenc_h264_tex`, `obs_nvenc_hevc_tex`, `obs_nvenc_av1_tex` alleen op RTX 40/50, `h264_texture_amf`, `h265_texture_amf`, `obs_qsv11_v2`, `obs_qsv11_hevc`, `obs_x264` — geen `x265`).
- `obs_4k_optimizer/config_writer.py` — schrijft uitsluitend naar het aparte profiel `4K Optimizer` (`basic.ini` en `recordEncoder.json`) en de scene-kopie `4K Optimizer.json` (met audio `mixers` op audio-bronnen) en zet deze actief in OBS's `user.ini` (indien aanwezig) of `global.ini`. Nooit `record.ini`.
- `obs_4k_optimizer/audio_setup.py` — beheert de audio-voorkeuren (`include_mix` en `track_names`, opgeslagen in `%LOCALAPPDATA%\OBS4KOptimizer\preferences.json`) en zet de sporen (`RecTracks` 7 of 3) en bron-mixers (5/6 of 1/2) op consistentie.
- `obs_4k_optimizer/api_server.py` — FastAPI REST API op `/api/...` plus servering van `app/dist` (inclusief SPA-fallback voor `/scan`, `/optimize`, `/configure`, `/audio` en 404 JSON voor onbekende `/api/...` paden).
- `obs_4k_optimizer/main.py` en `__main__.py` — CLI (`python -m obs_4k_optimizer` en `python -m obs_4k_optimizer.main`).
- `obs_4k_optimizer/websocket_client.py` — optionele WebSocket-client via `obsws-python` (`obsws_python.ReqClient`), zonder `obsws_python.model`. WebSocket wordt nooit gebruikt voor het offline schrijven van bestanden en breekt die flow nooit.

## Snel starten

Vanuit de map `python_tool` (met geïnstalleerde requirements):

```bash
python -m obs_4k_optimizer --help
python -m obs_4k_optimizer --scan
python -m obs_4k_optimizer --serve --port 8090
```

Het dashboard is dan bereikbaar op http://127.0.0.1:8090 (mits `app/dist` in de repository of bundle aanwezig is).

## Afhankelijkheden

- `requirements.txt`: alleen runtime-afhankelijkheden (`fastapi`, `uvicorn`, `psutil`, `obsws-python`, en `wmi` + `pywin32` met `sys_platform == "win32"` marker).
- `requirements-dev.txt`: `requirements.txt` plus `pytest`, `pytest-cov`, `httpx` (voor `fastapi.testclient`) en `pyinstaller`.
