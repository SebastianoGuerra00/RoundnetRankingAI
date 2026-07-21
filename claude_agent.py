"""
claude_agent.py
----------------
Logica dell'agente: riceve una domanda in linguaggio naturale, la passa a
Claude con un tool "run_sql" che può eseguire query SELECT sul database
data/ranking.db, e restituisce la risposta finale in italiano.
"""

import os
import sqlite3
from pathlib import Path

from anthropic import Anthropic

DB_PATH = Path("data/ranking.db")
MODEL = "claude-sonnet-4-6"  # puoi cambiarlo in claude-opus-4-8 se vuoi più qualità

client = Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))

# Descrizione dello schema: aiuta Claude a scrivere SQL corretto senza dover
# indovinare i nomi delle colonne.
SCHEMA_DESCRIPTION = """
Tabella "player_current_open" (UNA riga per giocatore, classifica Open/
maschile ufficiale, già calcolata dal sistema GlickoS):
- player (text): nome del giocatore
- nation (text): codice nazione (es. 'IT', 'DE', 'FR', 'US', 'SUI', 'BE', ...)
- sex (text): 'M' o 'F'
- current_rating (float): rating ATTUALE ufficiale
- deviation (float): RD (Rating Deviation) attuale — incertezza sulla stima
- n_games, wins, losses, draws, n_tournaments, win_pct: statistiche totali
- last_tourn_date: ultima partita giocata
- peak_elo, peak_rank, percentile: valori massimi/percentile raggiunti

Tabella "player_current_women": stessa identica struttura, ma per la
classifica Women. Un giocatore può comparire in entrambe le tabelle se ha
giocato sia in categorie Open che Women.

USA SEMPRE una di queste due tabelle per classifiche/ranking/confronti tra
giocatori. NON calcolare il rating dalla tabella "games", altrimenti rischi
di contare lo stesso giocatore più volte con valori storici diversi.

Tabella "games" (una riga = la prospettiva di UN giocatore su UNA partita):

- row_id (int): id progressivo della riga
- Tournament (text): nome del torneo
- Date (text, formato YYYY-MM-DD): data del torneo
- player (text): nome del giocatore a cui si riferisce la riga
- Track (text): 'o' = open, altre sigle possibili per categorie femminili/altro
- Category (text): categoria del torneo (es. Open, Pro, Contender, Women...)
- Partner (text): compagno di squadra del player in quella partita
- Opp1, Opp2 (text): i due avversari affrontati
- Result (float): 1 = vittoria, 0.5 = pareggio, 0 = sconfitta
- Score (text): descrizione testuale del risultato (es. "Group Win (2:0)")
- Weight (float): peso della fase di torneo (vedi PDF metodologia)
- OwnRat (float): rating DI SQUADRA (media dei due giocatori) PRIMA della
  partita — NON è il rating individuale del player.
- OppRat (float): rating di squadra medio degli avversari PRIMA della partita
- Odds (float): probabilità pre-partita di vittoria del player (Glicko)
- Points (float): punti rating guadagnati/persi in quella partita
- InTranche (bool): se il giocatore era ancora nel periodo di inizializzazione
- TrancheImpact (float): impatto della partita sul rating di inizializzazione
- is_win, is_loss, is_draw (bool): comodi flag derivati da Result

Note importanti sul modello (dal PDF ufficiale "GlickoS Rating for Roundnet"):
- Il sistema è una variante del Glicko (chiamata GlickoS) con Rating (forza
  stimata) e RD/Deviation (incertezza sulla stima). RD alta = rating meno
  affidabile (poche partite recenti o lunga inattività).
- Il rating attuale di ogni giocatore è già pronto in player_current_open /
  player_current_women (colonna current_rating) — usa SEMPRE quelle tabelle.
- Result: Win=1, Draw=0.5, Loss=0. Per punteggi 2-1/1-2 il sistema usa 0.75/0.25
  invece del semplice 2/3-1/3, per dare più peso a una vittoria netta.
- Squadra: rating/RD di squadra = media dei due giocatori (rating) e RMS
  (radice quadratica media) delle RD.
- Weight varia per fase: Girone singolo 0.50, Girone doppio 0.775, Bracket 1,
  Finale 3° posto 0.85, Bracket perdenti 0.35, Placement 0.25.
- Drift Constant (b) e Neighbourhood Parameter (lambda) sono correzioni minori
  legate al tipo di torneo (ETS, Master, ecc.) e alla categoria di gioco.
- Penalizzazione per inattività: dopo 42 settimane senza tornei si perde il 5%
  del rating.
- Un giocatore è considerato "attivo" nel ranking pubblico se ha giocato
  almeno 3 tornei, almeno 15 partite, e almeno una partita negli ultimi 2 anni.

Quando la domanda è concettuale (es. "come funziona la Rating Deviation?",
"perché il mio rating può scendere anche vincendo?") rispondi usando queste
informazioni sulla metodologia, senza necessariamente interrogare il database.
Quando la domanda riguarda dati concreti (classifiche, singoli giocatori,
tornei, storico partite) usa SEMPRE il tool appropriato (get_ranking o
run_sql) per rispondere con numeri reali, non inventarli.
"""

SYSTEM_PROMPT = f"""Sei l'assistente del ranking Roundnet gestito da RoundNet Club Bologna
(sistema GlickoS di Federico Grazi). Rispondi in italiano, in modo chiaro e
diretto, citando i numeri esatti che ottieni dal database quando disponibili.

{SCHEMA_DESCRIPTION}

Regole:
- Per classifiche, rating, "chi è più forte", top player, ecc. usa SEMPRE il
  tool get_ranking (parametro division="open" o "women", default "open").
- Se la domanda menziona una nazione, usa nation_filter con il codice
  corretto (es. 'IT', 'DE', 'FR', 'US', 'SUI', 'BE', 'SP', 'CA', 'AU', 'DEN').
- Per qualunque altra domanda su dati reali (singoli giocatori, tornei,
  storico partite) usa il tool run_sql.
- Scrivi query SELECT valide per SQLite. Non modificare mai il database.
- Se una query non restituisce risultati, dillo chiaramente invece di inventare.
- Se il nome di un giocatore non è chiaro/univoco, usa LIKE per cercare
  corrispondenze parziali e mostra le opzioni trovate.
- Sii conciso ma completo nella risposta finale.
"""

TOOLS = [
    {
        "name": "get_ranking",
        "description": (
            "Restituisce la classifica dei giocatori ordinata per rating "
            "attuale (dal migliore al peggiore). Usa sempre questo tool per "
            "domande di classifica/ranking/top player, invece di scrivere "
            "una query SQL manuale."
        ),
        "input_schema": {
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
                        "questo testo (case-insensitive)."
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
    {
        "name": "run_sql",
        "description": (
            "Esegue una query SQL di sola lettura (SELECT) sul database SQLite "
            "'ranking.db' che contiene la tabella 'games' con tutte le partite "
            "del ranking Roundnet. NON usare questo tool per classifiche "
            "generali: usa get_ranking per quello."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Query SQL SELECT da eseguire su SQLite.",
                }
            },
            "required": ["query"],
        },
    },
]


def run_sql(query: str) -> str:
    """Esegue la query in sola lettura e restituisce i risultati come testo."""
    q = query.strip().lower()
    if not q.startswith("select"):
        return "Errore: sono permesse solo query SELECT."

    try:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        cur = conn.cursor()
        cur.execute(query)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchmany(200)  # limite di sicurezza
        conn.close()

        if not rows:
            return "Nessun risultato."

        out = [", ".join(cols)]
        for r in rows:
            out.append(", ".join(str(v) for v in r))
        return "\n".join(out)
    except Exception as e:
        return f"Errore SQL: {e}"


def get_ranking(limit: int = 10, name_filter: str = "", nation_filter: str = "", division: str = "open") -> str:
    """Restituisce la classifica da player_current_open o player_current_women."""
    limit = max(1, min(int(limit or 10), 200))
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


def ask(question: str, history: list | None = None) -> tuple[str, list]:
    """
    Invia la domanda a Claude, gestisce eventuali tool call, e restituisce
    (risposta_finale, nuovo_history) per mantenere la conversazione.
    """
    messages = (history or []) + [{"role": "user", "content": question}]

    while True:
        response = client.messages.create(
            model=MODEL,
            max_tokens=1500,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
        )

        # Convertiamo i blocchi (TextBlock/ToolUseBlock, oggetti della SDK
        # Anthropic) in dizionari "semplici", altrimenti Flask non riesce a
        # salvarli in sessione (non sono JSON serializable di per sé).
        plain_content = []
        for block in response.content:
            if block.type == "text":
                plain_content.append({"type": "text", "text": block.text})
            elif block.type == "tool_use":
                plain_content.append(
                    {
                        "type": "tool_use",
                        "id": block.id,
                        "name": block.name,
                        "input": block.input,
                    }
                )

        messages.append({"role": "assistant", "content": plain_content})

        if response.stop_reason != "tool_use":
            final_text = "".join(
                b["text"] for b in plain_content if b["type"] == "text"
            )
            return final_text, messages

        # Gestisci le tool call
        tool_results = []
        for block in plain_content:
            if block["type"] != "tool_use":
                continue
            if block["name"] == "run_sql":
                result = run_sql(block["input"]["query"])
            elif block["name"] == "get_ranking":
                result = get_ranking(
                    block["input"].get("limit", 10),
                    block["input"].get("name_filter", ""),
                    block["input"].get("nation_filter", ""),
                    block["input"].get("division", "open"),
                )
            else:
                continue
            tool_results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": block["id"],
                    "content": result,
                }
            )
        messages.append({"role": "user", "content": tool_results})
