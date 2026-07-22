# Roundnet Ranking AI
Sito di accesso al chatbot:
https://roundnetrankingai.onrender.com

Chatbot che risponde a domande sul ranking GlickoS di RoundNet Club Bologna,
combinando:
- un database SQLite creato da due file dati (`data/games_archive.csv` con lo
  storico partite, `data/current_rating.csv` con le classifiche ufficiali
  Open/Women già calcolate, RD incluso)
- un LLM con **tool calling** — a scelta **Ollama** (locale, gratuito) o
  **Claude** (Anthropic API, a pagamento, più preciso) — che scrive ed
  esegue query SQL per rispondere con dati reali, e usa la metodologia del
  PDF per le domande concettuali.

## Struttura del progetto

```
roundnet_ai/
├── data/
│   ├── games_archive.csv       <- storico partite
│   ├── current_rating.csv      <- classifiche ufficiali Open/Women
│   ├── methodology_guide.pdf   <- il PDF con la spiegazione del sistema
│   └── ranking.db              <- generato da build_db.py (non versionare)
├── templates/
│   └── index.html              <- interfaccia chat
├── build_db.py                 <- CSV -> SQLite
├── claude_agent.py             <- logica dell'agente (system prompt + tool SQL)
├── app.py                      <- server Flask
├── requirements.txt
├── .env.example
└── .gitignore
```

## Setup Ollama (motore locale gratuito)

Il progetto ora supporta due motori: **Ollama** (locale, gratuito, gira sul
tuo PC) e **Claude API** (a pagamento, più preciso). Di default è impostato
su Ollama. Prima di procedere con il resto del setup, installa Ollama:

### 1. Installa Ollama
Scarica l'installer da **https://ollama.com/download** (c'è la versione
Windows) ed eseguilo. Dopo l'installazione, Ollama parte automaticamente in
background e resta in ascolto su `http://localhost:11434`.

### 2. Scarica un modello con tool calling
Apri PowerShell (non serve il venv per questo comando) ed esegui:

```powershell
ollama pull qwen2.5:7b
```

Il download è di alcuni GB, ci vorranno alcuni minuti. `qwen2.5:7b` è un buon
compromesso tra qualità nello scrivere SQL e requisiti hardware (serve
almeno 8GB di RAM libera). Se il tuo PC è più potente e vuoi risposte
migliori, puoi provare anche `qwen2.5:14b` (cambia poi `OLLAMA_MODEL` nel
file `.env` di conseguenza).

### 3. Verifica che Ollama funzioni
```powershell
ollama run qwen2.5:7b "Ciao, funzioni?"
```
Se ti risponde in chat, è tutto ok. Esci con `/bye`.

Ollama deve restare **in esecuzione in background** mentre usi il chatbot
(di solito parte da solo col PC; se non è attivo, apri l'app Ollama o
lancia `ollama serve` in un terminale separato).

## Setup Claude API (opzionale, a pagamento, più preciso)

Se preferisci risposte più affidabili (soprattutto su domande complesse o
query SQL articolate) e non ti dispiace un costo minimo a consumo, puoi usare
Claude invece di Ollama.

### 1. Crea una chiave API
Vai su **https://console.anthropic.com**, accedi o registrati, poi nel menu
a sinistra vai su **API Keys > Create Key**. Copia la chiave (inizia con
`sk-ant-api03-...`): viene mostrata una sola volta.

### 2. Aggiungi credito
Nella stessa Console vai su **Plans & Billing** e aggiungi un metodo di
pagamento con un minimo di credito. Le chiamate con Sonnet costano frazioni
di centesimo l'una: pochi dollari bastano per settimane di test personali.
Nota: questo è un account separato da un eventuale abbonamento Claude.ai/Pro
— l'uso via API è sempre a consumo.

### 3. Configura il file .env
Apri `.env` (creato al passo 4 del setup VSCode qui sotto, se non l'hai
ancora fatto vai prima lì) e imposta:

```
ENGINE=claude
ANTHROPIC_API_KEY=sk-ant-api03-la-tua-chiave-vera-qui
```

Attenzione a non lasciare spazi o virgolette attorno al valore, e a
sostituire per intero il segnaposto `sk-ant-xxxxxxxx...`.

### 4. Verifica
Con il venv attivo:
```powershell
python -c "from dotenv import load_dotenv; import os; load_dotenv(); k = os.environ.get('ANTHROPIC_API_KEY'); print('lunghezza:', len(k) if k else None)"
```
Una chiave vera è lunga circa 100+ caratteri. Se il numero è giusto, sei
pronto: avvia `python app.py` e nel terminale dovresti vedere
`Motore attivo: claude`.

Puoi passare da un motore all'altro in qualsiasi momento semplicemente
cambiando `ENGINE=ollama` / `ENGINE=claude` nel `.env` e riavviando il
server — nessun'altra modifica al codice è necessaria.

## Setup passo-passo in VSCode

### 1. Apri il progetto
Apri VSCode, poi `File > Apri Cartella...` e seleziona `roundnet_ai/`.
Installa l'estensione ufficiale "Python" di Microsoft se non l'hai già.

### 2. Crea un ambiente virtuale
Apri il terminale integrato di VSCode (`Terminal > Nuovo Terminale`, o
Ctrl+ò/Ctrl+`) ed esegui:

```bash
python3 -m venv venv
source venv/bin/activate        # su Windows: venv\Scripts\activate
```

In basso a destra in VSCode dovrebbe comparire l'interprete Python del venv;
se te lo chiede, selezionalo tu (Ctrl+Shift+P -> "Python: Select Interpreter"
-> scegli quello dentro `venv/`).

### 3. Installa le dipendenze

```bash
pip install -r requirements.txt
```

### 4. Configura il file .env
Copia `.env.example` in `.env`:

```bash
cp .env.example .env        # su Windows: copy .env.example .env
```

Poi segui la sezione "Setup Ollama" o "Setup Claude API" più sopra a seconda
del motore che vuoi usare (il default è Ollama, `ENGINE=ollama`).

### 5. Costruisci il database dal CSV

```bash
python build_db.py
```

Dovresti vedere un output tipo:
```
Righe: 254900 | Giocatori unici: 6996 | Tornei unici: 405
Fatto. Database creato in data/ranking.db
```

### 6. Avvia il server

```bash
python app.py
```

Apri il browser su **http://127.0.0.1:5000** e inizia a fare domande, ad
esempio:
- "Chi ha il rating più alto in Italia?"
- "Quante partite ha giocato Andrea Borsotti e quante ne ha vinte?"
- "Cos'è la Rating Deviation e perché è importante?"
- "Qual è stato l'upset più grande al Padova Sanctioned 2025?"
- "Confronta il numero di tornei giocati in Italia, Germania e Francia."

## Come funziona sotto il cofano

1. La tua domanda arriva a `app.py`, che la passa all'agente attivo
   (`local_agent.py` per Ollama o `claude_agent.py` per Claude, in base a
   `ENGINE` nel `.env`).
2. Il modello riceve un **system prompt** con lo schema del database e un
   riassunto della metodologia GlickoS (rating, RD, drift, pesi per fase, ecc.).
3. Se la domanda richiede dati reali, il modello chiama il tool `run_sql`,
   che esegue la query SELECT su `data/ranking.db` e ritorna i risultati.
4. Il modello legge i risultati e formula la risposta finale in italiano.
5. La cronologia della conversazione è salvata nella sessione Flask, così puoi
   fare domande di follow-up ("e nel 2024?").

## Aggiornare i dati in futuro

Quando l'autore del ranking ti manda dati aggiornati:
1. Sostituisci `data/games_archive.csv` e `data/current_rating.csv` con i
   nuovi file (servono entrambi).
2. Rilancia `python build_db.py` (ricrea il database da zero).
3. Riavvia `python app.py`.

Se in futuro riuscite a collegarvi a una fonte sempre aggiornata (es. un
Google Sheet condiviso o un endpoint), possiamo automatizzare anche questo
passaggio con uno scheduler — dimmelo quando ci arrivi.

## Prossimi miglioramenti possibili
- Aggiungere grafici (es. andamento rating nel tempo di un giocatore) con
  Plotly/Chart.js.
- Calcolare in una tabella separata il "rating attuale" e la RD stimata per
  ogni giocatore, invece di derivarli ogni volta via SQL.
- Aggiungere autenticazione se la vuoi rendere pubblica.
- Cache delle risposte più comuni per ridurre i costi API.

## Rendere il sito pubblico (sempre online, accessibile a chiunque)

Per un sito pubblico multi-utente, conviene usare **Claude API** (`ENGINE=claude`)
invece di Ollama: ospitare Ollama per traffico pubblico richiederebbe un tuo
server sempre acceso con hardware potente (costoso), mentre con Claude API
paghi solo centesimi per le domande effettivamente fatte, e l'hosting del
sito Flask in sé è economico o gratuito.

Il progetto è già pronto per il deploy:
- `Procfile` indica come avviarlo in produzione (con `gunicorn`, non il
  server di sviluppo di Flask)
- `app.py` ha un rate limiting di base per IP (di default: max 20 domande
  ogni ora) per proteggerti da abusi che farebbero lievitare i costi API
- Il database SQLite è statico (rigenerato da `build_db.py`), e le sessioni
  Flask sono salvate in cookie firmati lato client — quindi **non serve un
  disco persistente** sul server, l'app è "stateless" e adatta a hosting
  economici/serverless

### Passaggi

**1. Metti il progetto su GitHub** (necessario per la maggior parte degli
hosting con deploy automatico). Se non l'hai ancora fatto, segui i passaggi
che ti ho già indicato in precedenza in questa conversazione.

**2. Scegli un hosting.** Consigliati, dal più semplice:
- **Render** (https://render.com) — dashboard semplice, si collega
  direttamente al repo GitHub, piano gratuito disponibile (ma "si addormenta"
  dopo inattività: per restare sempre online 24/7 serve il piano Starter,
  circa $7/mese)
- **Railway** (https://railway.app) — simile a Render, fatturazione a consumo

**3. Su Render (esempio pratico):**
- Crea un account, poi **New > Web Service**
- Collega il tuo repository GitHub
- **Build Command:** `pip install -r requirements.txt && python build_db.py`
- **Start Command:** lascialo vuoto (userà il `Procfile` automaticamente)
- Nella sezione **Environment**, aggiungi le variabili (NON dal file `.env`,
  che non è su GitHub per sicurezza, ma direttamente qui nella dashboard):
  ```
  ENGINE=claude
  ANTHROPIC_API_KEY=sk-ant-api03-...
  FLASK_SECRET_KEY=una-stringa-lunga-e-casuale
  ```
- Clicca **Create Web Service**. Dopo qualche minuto di build, Render ti dà
  un URL pubblico tipo `https://roundnet-ai.onrender.com` — condividilo con
  chiunque.

**4. Imposta un limite di spesa su Anthropic Console**, per dormire sonni
tranquilli: vai su **console.anthropic.com > Plans & Billing** e imposta un
tetto massimo mensile, così anche in caso di traffico imprevisto la spesa
non può superare quella soglia.

**5. (Opzionale) Dominio personalizzato.** Sia Render che Railway permettono
di collegare un tuo dominio (es. `ranking.tuosito.it`) invece dell'URL
generato automaticamente, dalle impostazioni del servizio.
