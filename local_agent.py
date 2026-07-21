"""
local_agent.py
---------------
Versione dell'agente basata su Ollama (LLM locale, gratuito) invece
dell'API Anthropic. Stessa logica di claude_agent.py: schema del database
+ riassunto della metodologia GlickoS nel system prompt, tool "run_sql"
per interrogare dati reali.

Richiede che Ollama sia installato e in esecuzione sul tuo PC, con un
modello scaricato che supporti il "tool calling" (es. qwen2.5, llama3.1).

Vedi README.md per le istruzioni di installazione.
"""

import os
import sqlite3
from pathlib import Path

import ollama

DB_PATH = Path("data/ranking.db")

# Modello locale da usare. qwen2.5 è generalmente più affidabile di llama3.1
# nello scrivere SQL corretto. Cambialo con il nome esatto che hai scaricato
# con "ollama pull".
MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b")
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")

client = ollama.Client(host=OLLAMA_HOST)

SCHEMA_DESCRIPTION = """
Tabella "player_current_open" in SQLite (UNA riga per giocatore, classifica
Open/maschile ufficiale, già pre-calcolata dal sistema GlickoS):
- player (text): nome del giocatore
- nation (text): codice nazione (es. 'IT', 'DE', 'FR', 'US', 'SUI', 'BE', ...)
- sex (text): 'M' o 'F'
- current_rating (float): rating ATTUALE ufficiale
- deviation (float): RD (Rating Deviation) attuale — incertezza sulla stima
- n_games, wins, losses, draws, n_tournaments, win_pct: statistiche totali
- last_tourn_date: ultima partita giocata
- peak_elo, peak_rank, percentile: valori massimi/percentile raggiunti

Tabella "player_current_women" in SQLite: stessa struttura identica, ma per
la classifica Women. Un/a giocatore/giocatrice può comparire in entrambe le
tabelle se ha giocato sia in categorie Open che Women.

USA SEMPRE una di queste due tabelle per classifiche/ranking/"chi ha il
rating più alto"/confronti tra giocatori. NON calcolare il rating dalla
tabella "games": quella contiene una riga per ogni partita, quindi lo stesso
giocatore comparirebbe più volte con valori storici diversi.

Tabella "games" in SQLite (una riga = la prospettiva di UN giocatore su UNA partita):

- Tournament (text): nome del torneo
- Date (text, formato YYYY-MM-DD): data del torneo
- player (text): nome del giocatore a cui si riferisce la riga
- Category (text): categoria del torneo (Open, Pro, Contender, Women, ...)
- Partner (text): compagno di squadra del player in quella partita
- Opp1, Opp2 (text): i due avversari affrontati
- Result (float): 1 = vittoria, 0.5 = pareggio, 0 = sconfitta
- Score (text): risultato testuale (es. "Group Win (2:0)")
- Weight (float): peso della fase di torneo
- OwnRat (float): rating DI SQUADRA (media dei due giocatori) PRIMA della
  partita — NON è il rating individuale del player.
- OppRat (float): rating di squadra medio degli avversari PRIMA della partita
- Odds (float): probabilità pre-partita di vittoria del player
- Points (float): punti rating guadagnati/persi in quella partita
- is_win, is_loss, is_draw (bool 0/1): flag derivati da Result

Note sul sistema di ranking (GlickoS, variante del Glicko):
- Rating = forza stimata del giocatore. RD (deviation) = incertezza: più è
  alta, meno il rating è affidabile (poche partite recenti o inattività).
- Result: Win=1, Draw=0.5, Loss=0. Score 2-1/1-2 usano 0.75/0.25.
- Weight varia per fase: Girone singolo 0.50, Girone doppio 0.775, Bracket 1,
  Finale 3° posto 0.85, Bracket perdenti 0.35, Placement 0.25.
- Dopo 42 settimane di inattività si perde il 5% del rating.
- Attivo = almeno 3 tornei, 15 partite, 1 partita negli ultimi 2 anni.
"""

SYSTEM_PROMPT = f"""Sei l'assistente del ranking Roundnet di RoundNet Club Bologna
(sistema GlickoS). Rispondi SEMPRE in italiano, in modo chiaro e diretto.

{SCHEMA_DESCRIPTION}

Regole:
- Per classifiche, rating, "chi è più forte", top player, ecc. USA SEMPRE
  il tool get_ranking (scegli division="open" o "women" in base alla
  domanda; se non specificato, usa "open" di default). Non scrivere query
  SQL manuali per questo.
- Se la domanda menziona una nazione (es. "in Italia", "i migliori tedeschi"),
  usa il parametro nation_filter di get_ranking con il codice nazione
  corretto (es. 'IT', 'DE', 'FR', 'US', 'SUI', 'BE', 'SP', 'CA', 'AU', 'DEN').
- Per QUALSIASI altra domanda su dati reali (statistiche di un giocatore,
  tornei, storico partite) usa il tool run_sql. Non inventare mai numeri.
- Scrivi query SELECT valide per SQLite.
- Se un nome giocatore non è chiaro, usa LIKE per cercare corrispondenze.
- Per domande concettuali sulla metodologia, rispondi usando le note sopra.
- Sii conciso.
"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_ranking",
            "description": (
                "Restituisce la classifica dei giocatori ordinata per rating "
                "attuale (dal migliore al peggiore). USA SEMPRE QUESTO TOOL "
                "per qualunque domanda di classifica/ranking/top player/chi è "
                "più forte, invece di scrivere una query SQL manuale."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Quanti giocatori restituire (default 10).",
                    },
                    "name_filter": {
                        "type": "string",
                        "description": (
                            "Opzionale: filtra i giocatori il cui nome contiene "
                            "questo testo (case-insensitive). Lascia vuoto per "
                            "la classifica generale."
                        ),
                    },
                    "nation_filter": {
                        "type": "string",
                        "description": (
                            "Opzionale: codice nazione esatto (es. 'IT', 'DE', "
                            "'FR', 'US'). Lascia vuoto per la classifica "
                            "internazionale completa."
                        ),
                    },
                    "division": {
                        "type": "string",
                        "description": (
                            "'open' (default) per la classifica Open/maschile, "
                            "'women' per la classifica Women."
                        ),
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_sql",
            "description": (
                "Esegue una query SQL SELECT di sola lettura sul database "
                "SQLite con tutte le partite del ranking Roundnet. NON usare "
                "questo tool per classifiche/ranking generali: usa get_ranking."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Query SQL SELECT da eseguire.",
                    }
                },
                "required": ["query"],
            },
        },
    },
]


def get_ranking(limit: int = 10, name_filter: str = "", nation_filter: str = "", division: str = "open") -> str:
    limit = max(1, min(int(limit or 10), 200))  # limite di sicurezza
    table = "player_current_women" if str(division).lower().startswith("w") else "player_current_open"
    query = (
        f"SELECT player, nation, current_rating, deviation, n_games, wins, n_tournaments "
        f"FROM {table} "
    )
    conditions = []
    params = []
    if name_filter:
        conditions.append("player LIKE ?")
        params.append(f"%{name_filter}%")
    if nation_filter:
        conditions.append("nation = ?")
        params.append(nation_filter)
    if conditions:
        query += "WHERE " + " AND ".join(conditions) + " "
    query += "ORDER BY current_rating DESC LIMIT ?"
    params.append(limit)

    try:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        cur = conn.cursor()
        cur.execute(query, params)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
        conn.close()
        if not rows:
            return "Nessun risultato."
        out = [", ".join(cols)]
        for r in rows:
            out.append(", ".join(str(v) for v in r))
        return "\n".join(out)
    except Exception as e:
        return f"Errore: {e}"


def run_sql(query: str) -> str:
    q = query.strip().lower()
    if not q.startswith("select"):
        return "Errore: sono permesse solo query SELECT."
    try:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        cur = conn.cursor()
        cur.execute(query)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchmany(200)
        conn.close()
        if not rows:
            return "Nessun risultato."
        out = [", ".join(cols)]
        for r in rows:
            out.append(", ".join(str(v) for v in r))
        return "\n".join(out)
    except Exception as e:
        return f"Errore SQL: {e}"


def ask(question: str, history: list | None = None) -> tuple[str, list]:
    messages = history or [{"role": "system", "content": SYSTEM_PROMPT}]
    messages = messages + [{"role": "user", "content": question}]

    max_rounds = 5
    for _ in range(max_rounds):
        response = client.chat(
            model=MODEL,
            messages=messages,
            tools=TOOLS,
        )
        msg = response["message"]

        # Convertiamo l'oggetto Message di Ollama in un dizionario "semplice"
        # (str/list/dict), altrimenti Flask non riesce a salvarlo in sessione.
        tool_calls_raw = msg.get("tool_calls") or []
        tool_calls_plain = []
        for call in tool_calls_raw:
            fn = call["function"]
            args = fn["arguments"]
            # gli argomenti a volte arrivano come dict, a volte come oggetto: normalizziamo
            if not isinstance(args, dict):
                args = dict(args)
            tool_calls_plain.append({"function": {"name": fn["name"], "arguments": args}})

        plain_msg = {
            "role": msg.get("role", "assistant"),
            "content": msg.get("content", "") or "",
        }
        if tool_calls_plain:
            plain_msg["tool_calls"] = tool_calls_plain

        messages.append(plain_msg)

        if not tool_calls_plain:
            return plain_msg["content"], messages

        for call in tool_calls_plain:
            fn = call["function"]
            if fn["name"] == "run_sql":
                query = fn["arguments"].get("query", "")
                result = run_sql(query)
                messages.append({"role": "tool", "content": result})
            elif fn["name"] == "get_ranking":
                limit = fn["arguments"].get("limit", 10)
                name_filter = fn["arguments"].get("name_filter", "")
                nation_filter = fn["arguments"].get("nation_filter", "")
                division = fn["arguments"].get("division", "open")
                result = get_ranking(limit, name_filter, nation_filter, division)
                messages.append({"role": "tool", "content": result})

    # Se dopo max_rounds non ha ancora risposto in chiaro, forziamo una risposta
    return (
        "Non sono riuscito a formulare una risposta chiara. Prova a "
        "riformulare la domanda in modo più specifico.",
        messages,
    )
