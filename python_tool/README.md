# OBS 4K Optimizer

**Automatische 4K-opname configuratie voor OBS Studio**

Een Windows-tool die je hardware scant, optimale OBS-instellingen berekent voor 4K-video-opnamen, en OBS volledig configureert met meerdere aparte audiosporen.

## Functies

- **Hardware-scan**: Detecteert automatisch je CPU, GPU, RAM en beschikbare video-encoders
- **Slimme optimalisatie**: Berekent de beste encoder, preset, CQP/FPS op basis van je hardware
- **Automatische configuratie**: Past OBS-instellingen toe zonder handmatige tussenkomst
- **Multi-audio**: Configureert tot 6 aparte audiosporen (microfoon, systeemgeluid, mix)
- **Backup & Rollback**: Maakt automatisch een backup van je oude configuratie
- **WebSocket-ondersteuning**: Kan OBS live aansturen zonder herstarten (optioneel)

## Vereisten

- **Besturingssysteem**: Windows 10 of 11 (64-bit)
- **OBS Studio**: Geinstalleerd en minimaal een keer gestart
- **Python**: 3.10 of hoger (alleen voor broncode, niet voor .exe)
- **RAM**: Minimum 8 GB (16+ GB aanbevolen voor 4K)

## Installatie

### Optie 1: Voorgemaakte .exe (Aanbevolen)

1. Download de nieuwste release van de [Releases pagina](releases)
2. Pak het ZIP-bestand uit
3. Voer `OBS4KOptimizer.exe` uit als administrator

### Optie 2: Van broncode

```bash
# 1. Clone de repository
git clone https://github.com/jouw-repo/obs-4k-optimizer.git
cd obs-4k-optimizer

# 2. Maak een virtuele omgeving (optioneel maar aanbevolen)
python -m venv venv
venv\Scripts\activate

# 3. Installeer afhankelijkheden
pip install -r requirements.txt

# 4. Start de tool
python -m obs_4k_optimizer.main
```

## Gebruik

### Interactieve modus (standaard)

```bash
python -m obs_4k_optimizer.main
```

Een menu wordt weergegeven met opties:
1. **Volledige scan + optimalisatie + configuratie** - Alles in een keer
2. **Systeem scannen** - Alleen hardware-detectie
3. **Optimaliseren** - Instellingen berekenen
4. **Configuratie toepassen** - Instellingen naar OBS schrijven
5. **Backup terugzetten** - Oude configuratie herstellen
6. **WebSocket test** - Live OBS-aansturing
7. **Audio-routing instructies** - Hulp bij audio-setup

### Automatische modus

```bash
# Volledig automatisch (vraagt bevestiging)
python -m obs_4k_optimizer.main --auto

# Volledig automatisch (zonder vragen)
python -m obs_4k_optimizer.main --auto --yes

# Met specifiek profiel
python -m obs_4k_optimizer.main --auto --profile high
```

### Overige opties

```bash
# Alleen hardware scannen
python -m obs_4k_optimizer.main --scan

# Backup terugzetten
python -m obs_4k_optimizer.main --reset

# Audio-routing instructies tonen
python -m obs_4k_optimizer.main --audio-guide

# Uitgebreide logging
python -m obs_4k_optimizer.main --auto --verbose
```

## Hardware-profielen

De tool kiest automatisch het juiste profiel op basis van je hardware:

| Profiel | GPU | RAM | Resolutie | FPS | Encoder | CQP |
|---------|-----|-----|-----------|-----|---------|-----|
| **Ultra** | RTX 4080/4090 | 32GB+ | 4K | 60 | NVENC HEVC | 16 |
| **High** | RTX 3070-4070 | 16GB+ | 4K | 60 | NVENC H.264 | 18 |
| **Medium** | RTX 3060, RX 6700+ | 16GB | 4K | 60 | NVENC H.264 | 20 |
| **Low** | GTX 1660, RTX 3050 | 8GB+ | 4K | 30 | NVENC H.264 | 22 |
| **iGPU** | Intel UHD/Xe, AMD Vega | 8GB+ | 1440p | 30 | Quick Sync | CBR 25M |
| **Software** | Geen GPU | 8GB+ | 1080p | 30 | x264 | CRF 18 |

## Audiosporen

Na het configureren zijn er 3 audiosporen beschikbaar in je opnames:

| Spoor | Naam | Inhoud |
|-------|------|--------|
| 1 | Microfoon | Alleen je stem |
| 2 | Systeemgeluid | Alleen game/desktop audio |
| 3 | Mix | Beide gecombineerd |

**Handmatige stap in OBS:**
1. Open OBS Studio
2. Ga naar `Bewerken` > `Geavanceerde audio-eigenschappen` (Ctrl+Shift+A)
3. Bij Microfoon: vink alleen **Track 1** en **Track 3** aan
4. Bij Desktop Audio: vink alleen **Track 2** en **Track 3** aan

Je kunt nu in VLC of je video-editor kiezen welk spoor je wilt horen!

## WebSocket-ondersteuning

Voor live aansturing van OBS zonder te herstarten:

1. Open OBS Studio
2. Ga naar `Extra` > `WebSocket-server instellingen`
3. Schakel `WebSocket-server inschakelen` aan
4. (Optioneel) Stel een wachtwoord in
5. De tool detecteert en gebruikt WebSocket automatisch

## Building

### .exe maken met PyInstaller

```bash
# Installeer PyInstaller
pip install pyinstaller

# Build de .exe
build.bat

# Of handmatig:
pyinstaller --onefile --name "OBS4KOptimizer" --icon=assets\icon.ico obs_4k_optimizer\main.py
```

Het resultaat staat in de `dist/` map.

## Projectstructuur

```
obs_4k_optimizer/
├── __init__.py              # Package init
├── main.py                  # CLI entrypoint
├── constants.py             # Constanten en profielen
├── logger.py                # Logging infrastructuur
├── scanner.py               # Hardware-detectie
├── optimizer.py             # Instellingen-berekening
├── config_writer.py         # OBS-configuratie schrijven
├── audio_setup.py           # Audio-sporen configuratie
├── websocket_client.py      # OBS WebSocket client
└── utils.py                 # Utility-functies

assets/
└── icon.ico                 # Applicatie-icon

requirements.txt             # Python-afhankelijkheden
README.md                    # Deze file
build.bat                    # PyInstaller build script
```

## Troubleshooting

### "OBS niet gevonden"
- Zorg dat OBS Studio geinstalleerd is
- Start OBS minimaal een keer op om de configuratiemap aan te maken
- Controleer dat OBS in een standaardlocatie staat (`C:\Program Files\obs-studio`)

### "Geen schrijfrechten"
- Voer de tool uit als administrator (rechtermuisknop > Als administrator uitvoeren)
- Controleer dat je schrijfrechten hebt op `%APPDATA%\obs-studio`

### "Encoder niet gevonden"
- Installeer de nieuwste GPU-drivers
- Zorg dat je GPU hardware-encoding ondersteunt
- De tool valt automatisch terug op software-encoding (x264)

### "Configuratie werkt niet"
- Herstart OBS Studio na het toepassen van instellingen
- Controleer of het juiste profiel actief is in OBS
- Gebruik `--reset` om de originele configuratie te herstellen

## Logging

Logs worden opgeslagen in:
```
%LOCALAPPDATA%\OBS4KOptimizer\logs\obs_optimizer.log
```

Bij problemen, stuur dit logbestand mee met je bug report.

## Licentie

MIT License - Zie [LICENSE](LICENSE) voor details.

## Credits

- Ontwikkeld voor de OBS-community
- Geinspireerd door de behoefte aan eenvoudige 4K-opname configuratie

## Changelog

### v1.0.0
- Eerste release
- Hardware-detectie voor CPU, GPU, RAM
- Automatische encoder-selectie (NVENC, AMF, QSV, x264)
- 6 hardware-profielen (Ultra t/m Software)
- Multi-audiospoor configuratie
- Backup en rollback functionaliteit
- OBS WebSocket ondersteuning
- Uitgebreide CLI interface
