"""
build_db.py
-----------
Legge i due file dati:
- data/games_archive.csv : storico di tutte le partite (una riga per
  giocatore per partita). NOTA: OwnRat/OppRat qui rappresentano il rating
  DI SQUADRA (media dei due giocatori), non il rating individuale.
- data/current_rating.csv : rating ATTUALE ufficiale di ogni giocatore
  (calcolato dal sistema GlickoS), con RD, nazione, sesso, e ranking
  separati per categoria Open e Women.

e crea data/ranking.db (SQLite) con tre tabelle:
- games               : storico partite (da games_archive.csv)
- player_current_open : classifica Open attuale (una riga per giocatore)
- player_current_women: classifica Women attuale (una riga per giocatrice)

Esegui:
    python build_db.py
"""

import sqlite3
from pathlib import Path

import pandas as pd

CSV_GAMES_PATH = Path("data/games_archive.csv")
CSV_RATINGS_PATH = Path("data/current_rating.csv")
DB_PATH = Path("data/ranking.db")


def main():
    for p in (CSV_GAMES_PATH, CSV_RATINGS_PATH):
        if not p.exists():
            raise FileNotFoundError(f"Non trovo {p}. Mettilo in data/.")

    print(f"Leggo {CSV_GAMES_PATH} ...")
    games = pd.read_csv(CSV_GAMES_PATH)
    games = games.rename(columns={"Unnamed: 0": "row_id", "giocatore": "player"})
    games["Date"] = pd.to_datetime(games["Date"], errors="coerce")
    games["is_win"] = games["Result"] == 1
    games["is_loss"] = games["Result"] == 0
    games["is_draw"] = games["Result"] == 0.5

    print(f"  Righe: {len(games)} | Giocatori unici: {games['player'].nunique()} | "
          f"Tornei unici: {games['Tournament'].nunique()}")

    print(f"Leggo {CSV_RATINGS_PATH} ...")
    ratings = pd.read_csv(CSV_RATINGS_PATH)
    ratings = ratings.rename(columns={
        "Unnamed: 0": "row_id",
        "giocatore": "player",
        "Sesso": "sex",
        "Nazione": "nation",
    })
    print(f"  Giocatori: {len(ratings)} | con rating Open: {ratings['Rating_o'].notna().sum()} "
          f"| con rating Women: {ratings['Rating_w'].notna().sum()}")

    print(f"Scrivo {DB_PATH} ...")
    if DB_PATH.exists():
        DB_PATH.unlink()

    conn = sqlite3.connect(DB_PATH)
    games.to_sql("games", conn, index=False)

    cur = conn.cursor()
    cur.execute("CREATE INDEX idx_games_player ON games(player)")
    cur.execute("CREATE INDEX idx_games_tournament ON games(Tournament)")
    cur.execute("CREATE INDEX idx_games_date ON games(Date)")
    conn.commit()

    print("Creo le tabelle di classifica (Open e Women) ...")
    build_player_current_tables(ratings, conn)

    conn.close()
    print("Fatto. Database creato in data/ranking.db")


def build_player_current_tables(ratings: pd.DataFrame, conn: sqlite3.Connection) -> None:
    """
    Crea 'player_current_open' e 'player_current_women' a partire dalle
    colonne ufficiali _o / _w di current_rating.csv (già calcolate dal
    sistema GlickoS, non derivate da noi).
    """
    common_cols = {
        "Rating": "current_rating",
        "Deviation": "deviation",
        "Games": "n_games",
        "Win": "wins",
        "Draw": "draws",
        "Loss": "losses",
        "nTourn": "n_tournaments",
        "LastTourn": "last_tourn_date",
        "PeakElo": "peak_elo",
        "PeakRank": "peak_rank",
        "Percentile": "percentile",
    }

    for suffix, table_name in (("_o", "player_current_open"), ("_w", "player_current_women")):
        src_cols = {f"{k}{suffix}": v for k, v in common_cols.items()}
        cols_to_take = ["player", "sex", "nation"] + list(src_cols.keys())
        sub = ratings[ratings[f"Rating{suffix}"].notna()][cols_to_take].copy()
        sub = sub.rename(columns=src_cols)
        sub["win_pct"] = (sub["wins"] / sub["n_games"] * 100).round(1)

        sub.to_sql(table_name, conn, index=False, if_exists="replace")
        cur = conn.cursor()
        cur.execute(f"CREATE INDEX idx_{table_name}_rating ON {table_name}(current_rating)")
        cur.execute(f"CREATE INDEX idx_{table_name}_player ON {table_name}(player)")
        cur.execute(f"CREATE INDEX idx_{table_name}_nation ON {table_name}(nation)")
        conn.commit()
        print(f"  -> {table_name}: {len(sub)} giocatori")


if __name__ == "__main__":
    main()
