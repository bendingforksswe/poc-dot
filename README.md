# FossDot — Proof of Concept (PoC) Server

Prototipo della pipeline vocale lato server per la **RTB** del progetto FossDot (gruppo *Bending Forks*).

## Obiettivi del PoC

Questo ambiente dimostra l'integrazione end-to-end delle tecnologie scelte per il lato server:

- **Bridging Server (`server`)**: Rust con **Axum** e **Tokio** (gestione asincrona WebSocket con frame binari PCM 16 kHz 16-bit mono e frame JSON di controllo);
- **Dashboard web** (`dashboard`): **Angular** (gestione dell'ecosistema da interfaccia web)
- **VAD (`vad`)**: Python/FastAPI con **Silero VAD** (rilevamento del parlato e taglio dei silenzi);
- **STT (`stt`)**: Python/FastAPI con **Faster-Whisper** (`base`, `int8` su CPU, caching su volume Docker);
- **TTS (`tts`)**: Python/FastAPI con **Piper TTS** (voce italiana `it_IT-paola-medium`, caching su volume Docker);
- **LLM**: chiamate HTTP compatibili OpenAI configurabili via `.env` (API esterna, Ollama nativo sull'host o profilo Docker `--profile local-llm`), con **fallback automatico offline (`mock`)** se `LLM_API_KEY` non è impostata.

## Requisiti

- **Docker Desktop** (macOS/Windows, con backend WSL 2 attivo su Windows) oppure **Docker Engine + Docker Compose v2** (Linux, con utente aggiunto al gruppo `docker`: `sudo usermod -aG docker $USER`);
- *(Su Windows)* Impostare `git config --global core.autocrlf input` prima di clonare per evitare fine riga `CRLF`;
- *(Opzionale, per eseguire il simulatore o `cargo run` nativo)* Python 3.11+ e toolchain Rust (`rustup`).

## Avvio rapido (per tutti e per la verifica)

1. Copia il file di configurazione d'esempio:

   ```bash
   cp .env.example .env
   # Su Windows PowerShell: Copy-Item .env.example .env
   ```

   *(Se lasci `LLM_API_KEY` vuota, il server risponde in modalità `mock` offline così puoi comunque testare l'intera pipeline audio).*

2. Avvia l'intero stack:

   ```bash
   docker compose up --build
   ```

   Al primo avvio verranno scaricati i modelli Whisper e Piper nei volumi persistenti `stt_models` e `tts_models`.

3. Verifica lo stato dei servizi:

   ```bash
   curl -s http://127.0.0.1:8080/health
   ```

   Risposta attesa (con tutti i servizi pronti):

   ```json
   {"status":"ok","vad":true,"stt":true,"tts":true,"llm_mode":"mock"}
   ```

## Simulatore del dispositivo su PC (senza hardware ESP32)

In attesa dei microcontrollori ESP32-S3, `simulator/simulate.py` simula il dispositivo fisico sull'host (interfaccia grafica ridimensionabile con anello LED a 6 stati, wake word locale con `pymicro-wakeword`, streaming dal microfono in tempo reale, riproduzione su altoparlante, barge-in e riconnessione automatica):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r simulator/requirements.txt
# Nota su macOS: usare Python 3.11+ con Tk moderno (evitare Python 3.9 di sistema con Tk 8.5):
#   brew install python@3.12 python-tk@3.12 && /opt/homebrew/bin/python3.12 -m venv .venv
# Nota su Linux: assicurarsi che PortAudio e Tkinter siano presenti
#   (es. sudo apt install libportaudio2 python3-tk)
```

### Modalità interattiva live (GUI + microfono + speaker + wake word)

```bash
# Avvia la finestra ridimensionabile con l'anello LED simulato:
python simulator/simulate.py

# Elenca i microfoni e gli altoparlanti rilevati sull'host:
python simulator/simulate.py --list-devices

# Seleziona dispositivi audio e modello wake word specifici:
python simulator/simulate.py \
  --input-device "USB" \
  --output-device "Headphones" \
  --wakeword-model hey_jarvis

# Carica un modello custom microWakeWord (es. quando sarà addestrato "Fossdot"):
python simulator/simulate.py --wakeword-config simulator/models/fossdot.json

# Modalità live da terminale (senza finestra grafica):
python simulator/simulate.py --no-gui
```

**Stati dell'anello LED simulato:**
1. **Rosso lampeggiante**: non connesso al server (riconnessione automatica con backoff);
2. **Rosso fisso**: microfono in **Muto** (nessun ascolto wake word né invio audio);
3. **Spento**: `idle` (connesso, in attesa della wake word o del pulsante **Ascolta**);
4. **Blu fisso**: `listening` (invio audio PCM 16 kHz a blocchi in tempo reale; Silero VAD lato server chiude automaticamente la richiesta dopo ~1,2 s di silenzio);
5. **Blu fade-in / fade-out**: `processing` (elaborazione server VAD → STT → LLM → TTS);
6. **Blu interattivo**: `speaking` (riproduzione vocale con luminosità e alone reattivi al volume reale della risposta).

**Configurazione audio per ciascun host (senza conflitti Git):**
- Dal pannello **Audio e conversazione** nella GUI puoi scegliere **Mic** e **Out** a caldo; la scelta viene salvata localmente in `simulator/.device_config.json` (ignorato da Git).
- In alternativa puoi usare le variabili d'ambiente `SIM_INPUT_DEVICE`, `SIM_OUTPUT_DEVICE`, `SIM_WAKEWORD_MODEL`, `SIM_WAKEWORD_CONFIG` o i rispettivi flag CLI (priorità: `CLI > env > .device_config.json > default di sistema`).
- **Barge-in**: durante `processing` o `speaking`, premendo **Interrompi** (o **Muto**) la riproduzione locale si ferma subito e la pipeline sul server viene annullata. Con cuffie è possibile abilitare anche il barge-in vocale tramite wake word con `--barge-in-wakeword`.

### Modalità batch / test automatici (senza microfono)

```bash
# 1. Test completo senza microfono (genera una voce di test con Piper e la invia a blocchi real-time):
python simulator/simulate.py --text-tts "Ciao FossDot, dimmi che tutto funziona"

# 2. Test da file WAV registrato (aggiungi --play per ascoltare anche la risposta):
python simulator/simulate.py --input mia_registrazione.wav

# 3. Test silenzio (verifica che il VAD risponda `no_speech`):
python simulator/simulate.py --silence
```

Il file audio di risposta del server viene salvato in `output.wav` (disattivabile in modalità live con `--no-save-wav`).

## Modalità di sviluppo rapido (ibrida)

Le porte di `vad` (`8001`), `stt` (`8002`) e `tts` (`8003`) sono esposte solo su `127.0.0.1`. Chi sviluppa sul server Rust può evitare di ricompilare l'immagine Docker a ogni modifica:

```bash
# Terminale 1: avvia solo i microservizi Python
docker compose up vad stt tts

# Terminale 2: avvia il server Rust nativamente sul PC
cd server
cargo run
```

Per usare **Ollama in locale dentro Docker** (consigliato solo su host Linux con GPU, su macOS è preferibile Ollama nativo puntando `LLM_BASE_URL=http://host.docker.internal:11434/v1`):

```bash
docker compose --profile local-llm up --build
```

## Flusso di lavoro e verifica delle PR

1. Crea un branch `issue-<numero>-<breve-descrizione>` da `main`.
2. Apporta le modifiche e verifica localmente con `docker compose up --build` e `simulator/simulate.py`.
3. Apri una Pull Request verso `main`: la GitHub Action in `.github/workflows/ci.yml` controlla automaticamente `cargo fmt`, `cargo clippy`, `cargo test`, sintassi Python e validità di `docker-compose.yml`.
4. Il Verificatore esegue il checkout del branch della PR, avvia lo stack con `docker compose up --build`, ripete il test con il simulatore e approva con *Squash and Merge*.
