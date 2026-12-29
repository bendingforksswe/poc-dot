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

## Zitadel identity provider

Lo stack include un'istanza locale di Zitadel e il relativo database PostgreSQL. All'avvio:

```bash
docker compose up --build
```

- Zitadel console: `http://localhost:8082`
- Utente iniziale: il valore di `ZITADEL_ADMIN_USERNAME` (`admin` come default)
- Password iniziale: il valore di `ZITADEL_ADMIN_PASSWORD` (`Password1!` come default)
- Dashboard: `http://localhost:8081`

All'avvio iniziale, Compose crea automaticamente:

- il progetto `FossDot`;
- l'applicazione OIDC `FossDot Dashboard`;
- il client ID pubblicato in `dashboard/src/assets/auth-config.json`.
- il servizio Zitadel Login v2 per le pagine di accesso.

L'applicazione usa Authorization Code + PKCE con redirect URI `http://localhost:8081/` e post logout redirect URI `http://localhost:8081/`. Per usare porte o domini diversi, aggiornare `.env`, `ZITADEL_DASHBOARD_PORT` e il bootstrap OIDC in `docker-compose.yml`.

Impostare `ZITADEL_SESSION_COOKIE_SECRET` in `.env` con un valore casuale di almeno 32 caratteri prima di un deployment non locale.

La pagina `/register` crea gli utenti nell'istanza Zitadel tramite il server Rust; le credenziali amministrative non vengono inviate al browser. Gli indirizzi email vengono creati come non verificati. Configurare il servizio email e le policy di verifica di Zitadel per abilitare la verifica dell'indirizzo prima dell'accesso.

## Test end-to-end con il simulatore client (senza hardware ESP32)

In attesa dei microcontrollori ESP32-S3, `simulator/simulate.py` simula il client WebSocket del dispositivo:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r simulator/requirements.txt

# 1. Test completo senza microfono (genera una voce di test con Piper e la invia al server):
python simulator/simulate.py --text-tts "Ciao FossDot, dimmi che tutto funziona"

# 2. Test da file WAV registrato:
python simulator/simulate.py --input mia_registrazione.wav

# 3. Test silenzio (verifica che il VAD risponda `no_speech`):
python simulator/simulate.py --silence
```

Il file audio di risposta del server viene salvato in `output.wav`.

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
