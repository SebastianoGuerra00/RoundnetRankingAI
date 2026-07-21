"""
app.py
------
Piccola web app Flask con una chat per interrogare il ranking Roundnet.

Esegui:
    python app.py
poi apri http://127.0.0.1:5000
"""

import os
import time
from collections import defaultdict, deque

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request, session
from flask_session import Session

load_dotenv()  # legge il file .env se presente

# Scegli il motore: "ollama" (locale, gratuito) o "claude" (API, a pagamento)
ENGINE = os.environ.get("ENGINE", "ollama").lower()

if ENGINE == "claude":
    import claude_agent as agent
else:
    import local_agent as agent

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-secret-change-me")

# Le sessioni (cronologia chat) vengono salvate su file sul server, non nel
# cookie del browser: il cookie del browser ha un limite di circa 4KB, che
# una conversazione con più domande/risultati SQL può superare facilmente,
# causando errori silenziosi. Con il filesystem non c'è questo limite.
app.config["SESSION_TYPE"] = "filesystem"
app.config["SESSION_FILE_DIR"] = os.path.join(os.path.dirname(__file__), ".flask_session")
app.config["SESSION_PERMANENT"] = False
Session(app)

# --- Rate limiting semplice per IP (protegge i costi su un sito pubblico) ---
RATE_LIMIT_MAX_REQUESTS = int(os.environ.get("RATE_LIMIT_MAX_REQUESTS", 20))
RATE_LIMIT_WINDOW_SECONDS = int(os.environ.get("RATE_LIMIT_WINDOW_SECONDS", 3600))
_request_log = defaultdict(deque)


def is_rate_limited(ip: str) -> bool:
    now = time.time()
    log = _request_log[ip]
    while log and now - log[0] > RATE_LIMIT_WINDOW_SECONDS:
        log.popleft()
    if len(log) >= RATE_LIMIT_MAX_REQUESTS:
        return True
    log.append(now)
    return False


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/chat", methods=["POST"])
def chat():
    ip = request.headers.get("X-Forwarded-For", request.remote_addr) or "unknown"
    ip = ip.split(",")[0].strip()  # se dietro un proxy, prende il primo IP reale
    if is_rate_limited(ip):
        return jsonify({
            "error": f"Troppe richieste. Massimo {RATE_LIMIT_MAX_REQUESTS} "
                     f"domande ogni {RATE_LIMIT_WINDOW_SECONDS // 60} minuti. Riprova più tardi."
        }), 429

    data = request.get_json(force=True)
    question = (data.get("message") or "").strip()
    if not question:
        return jsonify({"error": "Messaggio vuoto"}), 400

    # Se il motore è cambiato rispetto all'ultima domanda (es. da Ollama a
    # Claude), i due formati di messaggi non sono compatibili: azzeriamo la
    # cronologia per evitare errori, invece di mandare al motore sbagliato
    # una history scritta nel formato dell'altro.
    if session.get("engine") != ENGINE:
        session["history"] = []
        session["turn_starts"] = []
        session["engine"] = ENGINE

    history = session.get("history", [])
    turn_starts = session.get("turn_starts", [])

    # Segniamo dove inizia questo turno PRIMA di chiamare l'agente, così
    # sappiamo qual è un punto di taglio "sicuro" (mai in mezzo a una coppia
    # tool_use/tool_result, che altrimenti Claude rifiuta con un 400).
    turn_starts.append(len(history))
    answer, new_history = agent.ask(question, history)

    # Teniamo solo gli ultimi MAX_HISTORY_TURNS turni COMPLETI, tagliando
    # sempre a un confine di turno valido — mai a un numero fisso di messaggi.
    max_turns = int(os.environ.get("MAX_HISTORY_TURNS", 6))
    if len(turn_starts) > max_turns:
        cut_at = turn_starts[-max_turns]
        new_history = new_history[cut_at:]
        turn_starts = [t - cut_at for t in turn_starts[-max_turns:]]

    session["history"] = new_history
    session["turn_starts"] = turn_starts

    return jsonify({"answer": answer})


@app.route("/api/reset", methods=["POST"])
def reset():
    session.pop("history", None)
    session.pop("turn_starts", None)
    return jsonify({"ok": True})


if __name__ == "__main__":
    print(f"Motore attivo: {ENGINE}")
    if ENGINE == "claude" and not os.environ.get("ANTHROPIC_API_KEY"):
        print("ATTENZIONE: variabile ANTHROPIC_API_KEY non impostata.")
    app.run(debug=True)
