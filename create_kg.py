import pandas as pd
from neo4j import GraphDatabase

# ───────────────── CONFIG & CONSTANTS ─────────────────

CONFIG_PATH = "config.txt"
CSV_PATH = "fpl_two_seasons.csv"


def read_config():
    config = {}
    with open("config.txt", "r", encoding="utf-16") as f:
        for line in f:
            key, value = line.strip().split("=")
            config[key] = value
    return config


config = read_config()
URI = config["URI"]
USERNAME = config["USERNAME"]
PASSWORD = config["PASSWORD"]

print(">>> create_kg.py has started running")
print("CONFIG LOADED:", config)

# Create a single global driver (faster than recreating it every time)
driver = GraphDatabase.driver(URI, auth=(USERNAME, PASSWORD))


# ───────────────── HELPER FUNCTIONS ─────────────────

def na_to_none(x):
    if pd.isna(x):
        return None
    return x


def run_write(query, parameters=None):
    with driver.session() as session:
        session.run(query, parameters or {})


def run_read(query, parameters=None):
    with driver.session() as session:
        return list(session.run(query, parameters or {}))


# ───────────────── DB RESET & INDEXES ─────────────────

def reset_database():
    """
    WARNING: Deletes everything in the current database.
    Call this at the start to rebuild KG from scratch.
    """
    print(">>> Resetting database: MATCH (n) DETACH DELETE n")
    run_write("MATCH (n) DETACH DELETE n")

   

def create_indexes():
    """
    Optional but highly recommended for speed.
    Creates indexes only if they don't already exist.
    """
    print(">>> Creating indexes (IF NOT EXISTS)...")

    index_queries = [
        """
        CREATE INDEX season_season_name IF NOT EXISTS
        FOR (s:Season) ON (s.season_name)
        """,
        """
        CREATE INDEX gameweek_season_gw IF NOT EXISTS
        FOR (g:Gameweek) ON (g.season, g.gw_number)
        """,
        """
        CREATE INDEX fixture_season_fixture IF NOT EXISTS
        FOR (f:Fixture) ON (f.season, f.fixture_number)
        """,
        """
        CREATE INDEX team_name IF NOT EXISTS
        FOR (t:Team) ON (t.name)
        """,
        """
        CREATE INDEX player_name_element IF NOT EXISTS
        FOR (p:Player) ON (p.player_name, p.player_element)
        """,
        """
        CREATE INDEX position_name IF NOT EXISTS
        FOR (pos:Position) ON (pos.name)
        """
    ]

    for q in index_queries:
        run_write(q)

    print(">>> Indexes created / ensured.")


# ───────────────── CREATION FUNCTIONS ─────────────────

def create_seasons(df):
    seasons = df["season"].dropna().unique()
    for season_name in seasons:
        run_write(
            """
            MERGE (:Season {season_name: $season_name})
            """,
            {"season_name": season_name},
        )
    print("Seasons created:", list(seasons))


def create_gameweeks(df):
    gw_df = df[["season", "GW"]].dropna().drop_duplicates()

    for _, row in gw_df.iterrows():
        season_name = row["season"]
        gw_number = int(row["GW"])

        run_write(
            """
            MATCH (s:Season {season_name: $season_name})
            MERGE (g:Gameweek {season: $season_name, gw_number: $gw_number})
            MERGE (s)-[:HAS_GW]->(g)
            """,
            {"season_name": season_name, "gw_number": gw_number},
        )
    print("Gameweeks created:", len(gw_df))


def create_teams(df):
    teams = pd.unique(
        pd.concat([df["home_team"], df["away_team"]]).dropna()
    )
    for team_name in teams:
        run_write(
            """
            MERGE (:Team {name: $name})
            """,
            {"name": team_name},
        )
    print("Teams created:", len(teams))


def create_fixtures(df):
    fx_df = df[
        [
            "season",
            "GW",
            "fixture",
            "kickoff_time",
            "team_h_score",
            "team_a_score",
            "home_team",
            "away_team",
        ]
    ].drop_duplicates(subset=["season", "fixture"])

    for _, row in fx_df.iterrows():
        season_name = row["season"]
        gw_number = int(row["GW"])
        fixture_number = int(row["fixture"])
        kickoff_time = na_to_none(row["kickoff_time"])
        team_h_score = na_to_none(row["team_h_score"])
        team_a_score = na_to_none(row["team_a_score"])
        home_team = row["home_team"]
        away_team = row["away_team"]

        run_write(
            """
            MATCH (g:Gameweek {season: $season_name, gw_number: $gw_number})

            MERGE (f:Fixture {
                season: $season_name,
                fixture_number: $fixture_number
            })
            SET f.kickoff_time = $kickoff_time,
                f.team_h_score = $team_h_score,
                f.team_a_score = $team_a_score

            MERGE (home:Team {name: $home_team})
            MERGE (away:Team {name: $away_team})

            MERGE (g)-[:HAS_FIXTURE]->(f)
            MERGE (f)-[:HAS_HOME_TEAM]->(home)
            MERGE (f)-[:HAS_AWAY_TEAM]->(away)
            """,
            {
                "season_name": season_name,
                "gw_number": gw_number,
                "fixture_number": fixture_number,
                "kickoff_time": kickoff_time,
                "team_h_score": team_h_score,
                "team_a_score": team_a_score,
                "home_team": home_team,
                "away_team": away_team,
            },
        )
    print("Fixtures created:", len(fx_df))


def create_positions(df):
    positions = df["position"].dropna().unique()
    for pos in positions:
        run_write(
            """
            MERGE (:Position {name: $name})
            """,
            {"name": pos},
        )
    print("Positions created:", list(positions))


def create_players(df):
    players_df = df[["name", "element", "position"]].dropna(
        subset=["name", "element"]
    ).drop_duplicates()

    for _, row in players_df.iterrows():
        player_name = row["name"]
        player_element = int(row["element"])
        position = row["position"]

        run_write(
            """
            MERGE (p:Player {
                player_name: $player_name,
                player_element: $player_element
            })
            SET  p.position = $position

            MERGE (pos:Position {name: $position})
            MERGE (p)-[:PLAYS_AS]->(pos)
            """,
            {
                "player_name": player_name,
                "player_element": player_element,
                "position": position,
            },
        )

    print("Players created:", len(players_df))


# ───────────────── BATCHED PLAYED_IN CREATION ─────────────────

def chunk_list(lst, chunk_size):
    """Yield successive chunk_size-sized chunks from lst."""
    for i in range(0, len(lst), chunk_size):
        yield lst[i:i + chunk_size]


def create_played_in(df):
    """
    FAST VERSION:
    Uses UNWIND batching instead of one MERGE per row.
    """

    all_rows = []

    for _, row in df.iterrows():
        all_rows.append({
            "season_name":    row["season"],
            "fixture_number": int(row["fixture"]),
            "player_name":    row["name"],
            "player_element": int(row["element"]),

            "minutes":          na_to_none(row["minutes"]),
            "goals_scored":     na_to_none(row["goals_scored"]),
            "assists":          na_to_none(row["assists"]),
            "total_points":     na_to_none(row["total_points"]),
            "bonus":            na_to_none(row["bonus"]),
            "clean_sheets":     na_to_none(row["clean_sheets"]),
            "goals_conceded":   na_to_none(row["goals_conceded"]),
            "own_goals":        na_to_none(row["own_goals"]),
            "penalties_saved":  na_to_none(row["penalties_saved"]),
            "penalties_missed": na_to_none(row["penalties_missed"]),
            "yellow_cards":     na_to_none(row["yellow_cards"]),
            "red_cards":        na_to_none(row["red_cards"]),
            "saves":            na_to_none(row["saves"]),
            "bps":              na_to_none(row["bps"]),
            "influence":        na_to_none(row["influence"]),
            "creativity":       na_to_none(row["creativity"]),
            "threat":           na_to_none(row["threat"]),
            "ict_index":        na_to_none(row["ict_index"]),
            "form":             na_to_none(row["form"]),
        })

    print(f"Preparing to create PLAYED_IN for {len(all_rows)} rows...")

    batch_size = 1000
    batch_number = 0

    for batch in chunk_list(all_rows, batch_size):
        batch_number += 1
        print(f"  → Writing batch {batch_number} ({len(batch)} rows)...")

        run_write(
            """
            UNWIND $rows AS row
            MATCH (p:Player {
                player_name: row.player_name,
                player_element: row.player_element
            })
            MATCH (f:Fixture {
                season: row.season_name,
                fixture_number: row.fixture_number
            })
            MERGE (p)-[r:PLAYED_IN]->(f)
            SET  r.minutes          = row.minutes,
                 r.goals_scored     = row.goals_scored,
                 r.assists          = row.assists,
                 r.total_points     = row.total_points,
                 r.bonus            = row.bonus,
                 r.clean_sheets     = row.clean_sheets,
                 r.goals_conceded   = row.goals_conceded,
                 r.own_goals        = row.own_goals,
                 r.penalties_saved  = row.penalties_saved,
                 r.penalties_missed = row.penalties_missed,
                 r.yellow_cards     = row.yellow_cards,
                 r.red_cards        = row.red_cards,
                 r.saves            = row.saves,
                 r.bps              = row.bps,
                 r.influence        = row.influence,
                 r.creativity       = row.creativity,
                 r.threat           = row.threat,
                 r.ict_index        = row.ict_index,
                 r.form             = row.form
            """,
            {"rows": batch},
        )

    print("PLAYED_IN relationships created (batched).")


def run_cypher_from_file(filename):
    with open(filename, "r", encoding="utf-8") as f:
        cypher = f.read()

    # Split on semicolons — each query ends with ";"
    queries = [q.strip() for q in cypher.split(";") if q.strip()]

    for i, q in enumerate(queries, 1):
        print(f"\n>>> Running Query {i}:")
        results = run_read(q)
        for record in results:
            print(dict(record))

# ───────────────── MAIN ─────────────────

if __name__ == "__main__":
    try:
        print(">>> Inside main block, starting KG creation...")

        df = pd.read_csv(CSV_PATH)
        print("Loaded CSV with shape:", df.shape)

        # 1) Start from a clean DB (delete everything)
        reset_database()

        # 2) Create indexes for speed
        create_indexes()

        # 3) Build KG
        create_seasons(df)
        create_gameweeks(df)
        create_teams(df)
        create_fixtures(df)
        create_positions(df)
        create_players(df)
        create_played_in(df)

        # 4) Sanity checks
        gw_count = run_read("MATCH (g:Gameweek) RETURN count(g) AS c")[0]["c"]
        player_count = run_read("MATCH (p:Player) RETURN count(p) AS c")[0]["c"]
        played_in_count = run_read("MATCH ()-[r:PLAYED_IN]->() RETURN count(r) AS c")[0]["c"]

        print("Gameweeks:", gw_count)
        print("Players:", player_count)
        print("PLAYED_IN:", played_in_count)


        print(">>> KG creation finished successfully.")


    except Exception as e:
        print(">>> ERROR while running create_kg.py:")
        print(repr(e))

    finally:
        driver.close()
        print(">>> Neo4j driver closed.")
