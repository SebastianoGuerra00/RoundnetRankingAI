"""
build_db.py
-----------
Legge data/games_arch.csv e crea data/ranking.db (SQLite).

Ogni riga del CSV rappresenta la prospettiva di UN giocatore su UNA partita
(quindi una partita di doppio genera 2 righe: una per ciascun membro del team).

Esegui:
    python build_db.py
"""

import sqlite3
from pathlib import Path

import pandas as pd

CSV_PATH = Path("data/games_arch.csv")
DB_PATH = Path("data/ranking.db")


def main():
    if not CSV_PATH.exists():
        raise FileNotFoundError(f"Non trovo {CSV_PATH}. Metti il CSV in data/.")

    print(f"Leggo {CSV_PATH} ...")
    df = pd.read_csv(CSV_PATH)

    # Pulizia base
    df = df.rename(columns={"Unnamed: 0": "row_id", "giocatore": "player"})
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")

    # Result: 1 = vittoria, 0 = sconfitta, 0.5 = pareggio (secondo il PDF)
    df["is_win"] = df["Result"] == 1
    df["is_loss"] = df["Result"] == 0
    df["is_draw"] = df["Result"] == 0.5

    print(f"Righe: {len(df)} | Giocatori unici: {df['player'].nunique()} | "
          f"Tornei unici: {df['Tournament'].nunique()}")

    print(f"Scrivo {DB_PATH} ...")
    if DB_PATH.exists():
        DB_PATH.unlink()

    conn = sqlite3.connect(DB_PATH)
    df.to_sql("games", conn, index=False)

    # Indici per velocizzare le query più comuni
    cur = conn.cursor()
    cur.execute("CREATE INDEX idx_games_player ON games(player)")
    cur.execute("CREATE INDEX idx_games_tournament ON games(Tournament)")
    cur.execute("CREATE INDEX idx_games_date ON games(Date)")
    conn.commit()

    print("Calcolo il rating attuale e le statistiche per ogni giocatore ...")
    build_player_current(df, conn)

    conn.close()

    print("Fatto. Database creato in data/ranking.db")


def build_player_current(df: pd.DataFrame, conn: sqlite3.Connection) -> None:
    """
    Crea la tabella 'player_current', con UNA riga per giocatore, contenente:
    - current_rating: OwnRat + Points dell'ULTIMA partita giocata (in ordine di data)
    - n_games, n_tournaments, wins, losses, draws
    - first_tourn_date, last_tourn_date

    Questo evita che un LLM debba scrivere query complesse (window function /
    subquery correlate) per calcolare il rating attuale: gli basta leggere
    direttamente da questa tabella già pronta.
    """
    df_sorted = df.sort_values("Date")

    # Rating attuale = OwnRat + Points dell'ultima riga (per data) di ogni giocatore
    last_rows = df_sorted.groupby("player").tail(1)[["player", "OwnRat", "Points", "Date"]]
    last_rows = last_rows.rename(columns={"Date": "last_tourn_date"})
    last_rows["current_rating"] = last_rows["OwnRat"] + last_rows["Points"]

    # Statistiche aggregate
    stats = df.groupby("player").agg(
        n_games=("is_win", "size"),
        wins=("is_win", "sum"),
        losses=("is_loss", "sum"),
        draws=("is_draw", "sum"),
        n_tournaments=("Tournament", "nunique"),
        first_tourn_date=("Date", "min"),
    ).reset_index()

    player_current = stats.merge(
        last_rows[["player", "current_rating", "last_tourn_date"]], on="player", how="left"
    )
    player_current["win_pct"] = (player_current["wins"] / player_current["n_games"] * 100).round(1)

    player_current.to_sql("player_current", conn, index=False, if_exists="replace")
    cur = conn.cursor()
    cur.execute("CREATE INDEX idx_player_current_rating ON player_current(current_rating)")
    cur.execute("CREATE INDEX idx_player_current_player ON player_current(player)")
    conn.commit()
    print(f"  -> tabella player_current creata con {len(player_current)} giocatori")


if __name__ == "__main__":
    main()
