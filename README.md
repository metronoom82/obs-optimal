# OBS 4K Optimizer

Een Windows-tool (met webdashboard én commandline) die OBS Studio configureert voor 4K-opnames met meerdere audiosporen, **zonder je bestaande profielen of scene-collecties aan te raken**.

Repository: https://github.com/metronoom82/obs-optimal

---

## Hoe het werkt (en waarom het veilig is)

Deze tool schrijft **niet** rechtstreeks over je bestaande profiel of scene-collectie heen. Bij het toepassen gebeurt dit — en dit alleen:

1. Er wordt een echte, manifest-gedreven **back-up** bewaard in:
   `%LOCALAPPDATA%\OBS4KOptimizer\backups\<YYYYMMDD_HHMMSS>\` (bestand `manifest.json` + kopieën van de te wijzigen bestanden).
2. Er wordt een **apart profiel `4K Optimizer`** aangemaakt of bijgewerkt in `basic/profiles/4K Optimizer/`, gekopieerd vanaf je huidige profiel en aangepast met echte OBS-instellingen:
   - `basic.ini` met o.a. `[General] Name=4K Optimizer`, `[Video]` (`BaseCX`, `BaseCY`, `OutputCX`, `OutputCY`, `FPSType=0`, `FPSCommon`, `ScaleType` in kleine letters), `[Output] Mode=Advanced`, `[AdvOut]` (`RecType=Standard`, `RecFormat2` zoals `mkv`, `RecEncoder` = exacte OBS encoder-ID, `RecTracks` = bitmask van op te nemen sporen), `[Audio]` (`SampleRate=48000`, `ChannelSetup=Stereo`).
   - `recordEncoder.json` (een plat JSON-object in de profielmap dat OBS rechtstreeks aan de encoder-update geeft) met geldige instellingen voor jouw encoder. Er bestaat in OBS **geen** bestand genaamd `record.ini` — onze tool maakt of leest die niet.
3. Er wordt een **kopie van je actieve scene-collectie** gemaakt: `basic/scenes/4K Optimizer.json`.
   - De `"name"` in de kopie wordt `"4K Optimizer"`.
   - Op microfoon-bronnen en systeemgeluid-bronnen (zowel bronnen in `"sources"` als de globale apparaten `AuxAudioDevice1..4` en `DesktopAudioDevice1..2`) zetten we de OBS-eigen `mixers` bitmask.
   - Je originele scene-collectie `.json` wordt **niet** veranderd.
4. In OBS's gebruikersconfig (`user.ini` als dat bestaat bij jouw OBS-versie, anders `global.ini`) wordt onder `[Basic]` ingesteld welke profiel en scene-collectie OBS bij het starten laadt:
   - `Profile=4K Optimizer`
   - `ProfileDir=4K Optimizer`
   - `SceneCollection=4K Optimizer`
   - `SceneCollectionFile=4K Optimizer.json`

   Zodra je OBS handmatig opnieuw opstart (OBS moest gesloten zijn bij het schrijven!) staan je eigen profielen en scene-collecties nog gewoon in de OBS-menu's onder Profiel en Scene Collectie.

> **Harde veiligheidsregel: OBS mag niet draaien.**
> Deze tool kijkt of `obs64.exe` / `obs32.exe` / `obs` loopt (exacte procesnaam — onze eigen toolnaam matcht dus nooit).
> Zolang OBS draait, **weigeren** `apply` (`Configuratie toepassen` en `--auto`) en `rollback` (`--reset`) direct en schrijven ze nul bestanden.
> Er is bewust **geen** knop of vlag om daar toch doorheen te gaan. Deze tool sluit OBS **nooit** zelf af en herstart OBS **nooit**.

---

## Windows-stappenplan in ~10 minuten

### Benodigdheden vóór je begint (minuut 0–2)
- **Windows 10 of 11.**
- **Python 3.10 of hoger** geïnstalleerd vanaf https://www.python.org/downloads/.
  - Vink tijdens het installeren het vakje **"Add python.exe to PATH"** aan!
  - Controleer het in `cmd`: typ `python --version`.
- **OBS Studio** is geïnstalleerd en **minimaal één keer gestart** zodat OBS zijn configuratiemap (`%APPDATA%\obs-studio`) heeft aangemaakt.
- Je hebt een internetverbinding nodig bij de eerste installatie (om `fastapi`, `uvicorn`, `psutil` enz. te downloaden).

### De 10-minuten gids

1. **Download de repository** als ZIP (Code → Download ZIP op GitHub) en pak hem uit naar een vaste map (bijvoorbeeld `C:\Tools\obs-optimal`), of gebruik `git clone https://github.com/metronoom82/obs-optimal.git`.
2. **Dubbelklik op `INSTALL.bat`** (minuut 1–3).
   - Er wordt een aparte virtuele Python-omgeving aangemaakt in `python_tool\.venv` (je systeem-Python blijft schoon).
   - De runtime-pakketten uit `requirements.txt` worden geïnstalleerd (`fastapi`, `uvicorn`, `psutil`, `obsws-python` en op Windows ook `wmi` en `pywin32`).
   - Bij een groen scherm "Installatie geslaagd!" ben je klaar. Lukt het niet? Lees de foutmelding in het zwarte venster (meestal staat Python niet in `PATH`).
3. **Sluit OBS Studio volledig af** (minuut 3–4), als het nu open staat. Sla in OBS eventuele openstaande scènewijzigingen eerst op door normaal via *Bestand → Sluiten* af te sluiten.
4. **Dubbelklik op `START.bat`** (minuut 4–5).
   - `START.bat` controleert eerst of onze eigen server al op `http://127.0.0.1:8090/api/status` draait. Zo ja, opent het meteen de browser.
   - Zo niet, start het `python_tool\.venv\Scripts\python.exe -m obs_4k_optimizer --serve --port 8090` vanuit de map `python_tool` in een eigen venster (`OBS 4K Optimizer - Server`), pollt tot de server antwoordt en opent daarna pas de browser op **http://127.0.0.1:8090**.
   - Laat het servervenster open staan zolang je het dashboard gebruikt.
5. **Systeemscan in het dashboard** (minuut 5–6):
   - Klik in het linker menu op **Systeemscan** of ga naar http://127.0.0.1:8090/scan.
   - De tool leest CPU, RAM, GPU(s) en OBS-locatie uit (met `psutil`, eventueel WMI op Windows — geen zware benchmarks, `dxdiag` maximaal één keer als extra hulpmiddel).
   - Controleer of je grafische kaart herkend is. Wordt je GPU niet herkend (bijv. door beperkte rechten)? Geen ramp — in de volgende stap kun je het profiel handmatig kiezen.
6. **Optimalisatie kiezen** (minuut 6–7):
   - Klik op **Optimalisatie**. De backend berekent via `/api/optimize` passende instellingen:
     - NVIDIA GPU: NVENC H.264 (`obs_nvenc_h264_tex`) of HEVC (`obs_nvenc_hevc_tex`) met CQP-kwaliteit en preset `p4`/`p5`.
       - NVENC AV1 (`obs_nvenc_av1_tex`) wordt **uitsluitend** gebruikt als er een **RTX 40-serie of RTX 50-serie** kaart is — nooit op RTX 20- of RTX 30-kaarten (die hebben geen AV1-encoder).
     - AMD GPU: AMF (`h264_texture_amf` of `h265_texture_amf`) met CQP en `quality`/`balanced` preset.
     - Intel geïntegreerde GPU: QuickSync (`obs_qsv11_v2`) met ICQ-kwaliteit en `target_usage`.
     - Alleen CPU: `obs_x264` met CRF en `veryfast` preset (verlaagt indien nodig de doel-resolutie naar 1080p30 om frame-drops te voorkomen).
   - Container staat standaard op **MKV** (aanbevolen voor meerdere audiosporen en veilig bij een crash).
   - Wil je een andere resolutie, FPS of het handmatige niveau proberen? Pas het bovenin de keuzeblokken aan en klik op **Herbereken met deze keuze**.
7. **Audio voorkeuren instellen (optioneel, nu of later)** (minuut 7–8):
   - Ga naar **Audio Setup** (http://127.0.0.1:8090/audio).
   - Kies of je een apart **Mix-spoor (spoor 3)** wilt:
     - **Mix aan (standaard):** Spoor 1 = alleen microfoon, Spoor 2 = alleen systeemgeluid, Spoor 3 = mix van beide (`RecTracks=7`; mic-bronnen `mixers=5`, systeemgeluid-bronnen `mixers=6`).
     - **Mix uit:** Spoor 1 = microfoon, Spoor 2 = systeemgeluid (`RecTracks=3`; mic `mixers=1`, systeemgeluid `mixers=2`).
   - Pas desgewenst de namen van de sporen aan (voor `Track1Name` t/m `Track3Name` in OBS) en klik op **Audio voorkeuren opslaan**.
   - Deze keuze wordt opgeslagen via `/api/audio` en automatisch toegepast zodra je in de volgende stap op toepassen klikt!
8. **Configureren / toepassen** (minuut 8–9):
   - Ga naar **Configuratie** (http://127.0.0.1:8090/configure).
   - Bovenaan staat de echte OBS-status. Als daar staat *"OBS draait — sluit OBS voor Apply"* moet je eerst OBS afsluiten (andere opties zijn er niet).
   - Klik op **Back-up maken & Configuratie toepassen**.
   - Het dashboard toont nu de echte stappen van de server, waar de back-up staat en bevestigt dat profiel `4K Optimizer` en collectie `4K Optimizer` zijn aangemaakt en ingesteld. Je originele bestanden zijn niet aangepast.
9. **In OBS controleren en testopname maken** (minuut 9–10):
   - Start **OBS Studio** opnieuw op. Rechtsonder staat **Profiel** al op **4K Optimizer** en **Scene Collectie** ook op **4K Optimizer**.
   - Check in de mixer of je microfoon en je systeemgeluid bewegen wanneer je geluid maakt.
   - Open *Instellingen → Uitvoer* (Output Mode staat nu op *Geavanceerd*) en controleer bij *Opname-instellingen* de videocoder en de audiosporen. Open ook *Bewerken → Geavanceerde audio-eigenschappen* om de spoor-vinkjes te zien.
   - Maak een **testopname van 20–30 seconden** waarop je tegen je microfoon praat én op je bureaublad een filmpje of geluidje afspeelt. Stop de opname.
   - Open het bestand in **VLC Media Player**: kijk in het menu *Audio → Audiospoor* of de tracks erin staan. Kopieer je opname tijdelijk naar een map op je SSD als je direct na het opnemen meteen test.

### Niet tevreden? Alles binnen 30 seconden terugzetten (Rollback)
- **Via het dashboard:** op het tabblad **Configuratie** bij *Back-ups & Terugzetten* op **Terug naar originele staat** klikken (werkt alleen als OBS gesloten is!). Deze knop zet de allereerste back-up terug: exact de staat van vóórdat deze tool iets aanmaakte, ook als je meerdere keren op rij hebt toegepast. Wil je naar een specifieke tussen-snapshot, klik dan in de lijst bij die back-up op **Deze herstellen**.
- **Of via de commandline:**
  ```bat
  cd python_tool
  .venv\Scripts\python.exe -m obs_4k_optimizer --reset
  ```
- Wat rollback doet: herstelt de bestanden die in het manifest stonden met hun exacte bytes (`existed_before`), verwijdert alleen de bestanden die die run nieuw had aangemaakt (`existed_before=False`) en verwijdert de lege `4K Optimizer` profielmap via een veilige `rmdir()` (het verwijdert nooit recursief mappen!). Daarna staat je vorige profiel en scene-collectie weer actief in OBS.

---

## Commandline-gebruik (CLI)

Je kunt de tool ook zonder dashboard gebruiken vanuit de map `python_tool` (zorg dat je Python-pakketten in je omgeving hebt geïnstalleerd, bij voorkeur via de `.venv` die `INSTALL.bat` maakt):

```bat
cd python_tool

REM Help tonen
.venv\Scripts\python.exe -m obs_4k_optimizer --help

REM Alleen systeem scannen
.venv\Scripts\python.exe -m obs_4k_optimizer --scan

REM Interactieve menu-modus
.venv\Scripts\python.exe -m obs_4k_optimizer

REM Volledig automatisch (vraagt eerst bevestiging)
.venv\Scripts\python.exe -m obs_4k_optimizer --auto

REM Volledig automatisch zonder vragen (WEIGERT alsnog zolang OBS draait!)
.venv\Scripts\python.exe -m obs_4k_optimizer --auto --yes

REM Forceer een bepaald profiel-niveau (ultra, high, medium, low, igpu, software)
.venv\Scripts\python.exe -m obs_4k_optimizer --auto --profile high --yes

REM Laatste back-up terugzetten (weigert zolang OBS draait)
.venv\Scripts\python.exe -m obs_4k_optimizer --reset

REM Audio-uitleg in de terminal
.venv\Scripts\python.exe -m obs_4k_optimizer --audio-guide

REM Het webdashboard starten op een specifieke poort
.venv\Scripts\python.exe -m obs_4k_optimizer --serve --port 8090
```

Korte vlaggen zoals `-s`, `-a`, `-y`, `-p`, `-r` werken allemaal. Ook `python -m obs_4k_optimizer.main ...` werkt identiek.

---

## Bouwen naar een losse .exe (PyInstaller)

> **Eerlijk over wat wel en niet getest is:**
> Deze reparatie is ontwikkeld en automatisch getest in een **Linux-sandbox**.
> In die Linux-sandbox zijn **geen Windows-binary (`.exe`) gebouwd en getest**, zijn de `.bat`-scripts **niet in een echte Windows `cmd.exe` uitgevoerd**, en is de tool **niet tegen een echte, draaiende OBS Studio-installatie op Windows-hardware gedraaid**.
> Wel zijn de paden en sleutels geverifieerd aan de hand van de OBS Studio broncode (`AdvancedOutput.cpp`, `OBSBasicSettings.cpp`, `OBSApp.cpp`, `OBSBasic_Profiles.cpp`, `OBSBasic_SceneCollections.cpp`, `libobs/util/config-file.c` en de encoder-plugins), en wordt alles in tests opgeslagen en hersteld in een gesimuleerde OBS-mapstructuur.

Mocht je zelf in Windows een `.exe` willen bouwen:
1. Voer eerst `INSTALL.bat` uit (maakt `python_tool\.venv`).
2. Draai daarna `build.bat` in de hoofdmap.
   - Als `app\dist\index.html` nog niet bestaat probeert het script `npm install` en `npm run build` uit te voeren in `app/` (hiervoor moet Node.js geïnstalleerd zijn; in deze repo is de gebouwde `app/dist` al meegeleverd!).
   - PyInstaller wordt aangeroepen met `--paths python_tool` en `--add-data "app\dist;app/dist"` via `python_tool\build_entry.py`, zodat `obs_4k_optimizer` als normaal Python-package wordt ingeladen en de frontend-map mee in de bundel komt.
3. De resulterende executable staat in `dist\OBS4KOptimizer.exe`. Dubbelklikken start het webdashboard; met `--help`, `--scan`, `--serve` enz. kun je de CLI-modus van de exe gebruiken.

---

## Hoe de audio-tracks werken in OBS (korte uitleg)

- Elke audiospeler in de OBS mixer ("Tracks 1–6") hoort bij een **mix** van bronnen.
- Op elke bron staat in de scene-JSON een bitmask-veld `mixers`:
  - Track 1 = bit `1` (waarde 1)
  - Track 2 = bit `2` (waarde 2)
  - Track 3 = bit `4` (waarde 4)
- De instelling `RecTracks` in `basic.ini` (`[AdvOut]`) bepaalt welke van die 6 tracks daadwerkelijk in het opnamebestand terechtkomen (bitmask: 1 = track 1, 2 = track 2, 4 = track 3, dus `RecTracks=7` = tracks 1, 2 én 3).
- Onze routing in de **scene-collectiekopie**:
  - Microfoon-bronnen (`wasapi_input_capture`, enz.) en `AuxAudioDevice1..4` krijgen `mixers=5` (sporen 1 en 3) of `mixers=1` (alleen spoor 1).
  - Bureaubladgeluid-bronnen (`wasapi_output_capture`, enz.) en `DesktopAudioDevice1..2` krijgen `mixers=6` (sporen 2 en 3) of `mixers=2` (alleen spoor 2).
  - Scene-containers (`id="scene"`) en andere bronnen (zoals `monitor_capture`, `game_capture` of losse browser/media-brongegevens) laten we op hun bestaande instelling staan. Wil je een andere bron óók in de mix op track 3? Zet die in OBS dan onder *Geavanceerde audio-eigenschappen* aan op Track 3!

---

## Ontwikkelen en testen

Installeren voor ontwikkeling (vanuit `python_tool/` of root met `-r python_tool/requirements-dev.txt`):
```bash
pip install -r requirements-dev.txt
pytest tests -v
```

Frontend bouwen en linten (in `app/`):
```bash
cd app
npm install
npm run build   # tsc -b && vite build -> schrijft naar app/dist
npm run lint
```

### Welke tests er zijn (`tests/`)
De suite gebruikt `tmp_path` en `monkeypatch` om `APPDATA` en `LOCALAPPDATA` tijdelijk naar een wegwerpmappen te leiden en OBS-processen te simuleren. Er zijn tests voor:
- Harde blokkade van apply én rollback (direct én via `/api/apply`, `/api/reset` en CLI) wanneer `obs64.exe` draait — met bewijs dat geen enkel bestand verandert en er geen back-upmap ontstaat.
- Schrijven in echte bestanden (`basic.ini` met `Key=Value` zonder spaties, `%` plattehouder behouden, `RecFormat2`, `RecEncoder`, `RecTracks`; platte `recordEncoder.json` met gemergde keys; afwezigheid van `record.ini`).
- Byte-identieke originele `basic.ini`, `recordEncoder.json` en `Original.json` na apply.
- Byte-identieke rollback (ook na 2 applies kort achter elkaar), `user.ini` vs `global.ini` gedrag, en `[Locations]`-paden.
- `dxdiag` niet worden aangeroepen op Linux (spy op `subprocess.run`).
- Geen NVENC AV1 op RTX 20/30/30xx (zelfs niet als expliciet gevraagd), wél op RTX 4080/4090/5080; QSV zonder `preset`, x264 met `crf` en zonder `cqp`, AMF HEVC zonder H.264-`profile`.
- Alle frontend-routes via F5 en JSON-404 op onbekende `/api/...`.
