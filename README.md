# OBS 4K Optimizer (obs-optimal)

Herstelproject voor de **OBS 4K Optimizer** tool (hardware-scannen, advies voor 4K-opnamen in OBS Studio en een lokale webinterface).

## Status

Dit is **Fase 0: de schone startbasis** op branch `arena/6358a189-obs-optimal`, gebaseerd op `obs optimizer v2.zip` van Google Drive (aangevuld met de latere fix in `api_server.py` zodat het dashboard op `/` opent, en met de paden aangepast aan de structuur hieronder).

> **Belangrijk — nog niet veilig om op je echte OBS te laten schrijven.**
> Dit is de originele code als uitgangspunt. De problemen uit het reparatieplan (waaronder schrijven naar `record.ini` i.p.v. `basic.ini`/`recordEncoder.json`, risico's rond back-up/terugzetten en het kwijtraken van scan-gegevens tussen pagina's) zitten hier nog in en worden in de volgende fases gerepareerd. Maak een back-up van OBS voordat je deze basisversie op een echte OBS-installatie probeert.

## Mappenstructuur

- `app/` — React/Vite webdashboard (TypeScript + Tailwind + shadcn/ui). De kant-en-klare build staat in `app/dist/` zodat je zonder `npm install` kunt starten.
- `python_tool/` — De Python-backend (`obs_4k_optimizer`), CLI, FastAPI-server (`api_server.py`), `requirements.txt` en `setup.py`.
- `INSTALL.bat` — Installeert de Python-afhankelijkheden.
- `START.bat` — Start de lokale server op `http://127.0.0.1:8090` en opent het dashboard.
- `build.bat` — Script voor een `.exe` via PyInstaller (wordt verder hersteld in een latere fase).

## Handmatig starten (voor ontwikkelaars)

```bash
# Backend (vanuit de map python_tool)
cd python_tool
pip install -r requirements.txt
python -m obs_4k_optimizer.main --serve

# Frontend opnieuw bouwen (optioneel; app/dist is al meegeleverd)
cd ../app
npm ci
npm run build
```
