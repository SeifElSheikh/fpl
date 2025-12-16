from __future__ import annotations

from dataclasses import dataclass
from typing import List, Dict, Any, Optional

import numpy as np
from sentence_transformers import SentenceTransformer

from .neo4j_client import Neo4jClient


# ─────────────────────────────────────────────────────────
#  Load TWO embedding models once
# ─────────────────────────────────────────────────────────

_MODEL_MAIN_NAME = "sentence-transformers/all-MiniLM-L6-v2"
_MODEL_ALT_NAME = "sentence-transformers/all-mpnet-base-v2"  # second model

print(f"[embedding_retrieval] Loading MAIN embedding model: {_MODEL_MAIN_NAME}")
_MODEL_MAIN = SentenceTransformer(_MODEL_MAIN_NAME)

print(f"[embedding_retrieval] Loading ALT embedding model:  {_MODEL_ALT_NAME}")
_MODEL_ALT = SentenceTransformer(_MODEL_ALT_NAME)


def embed_text_main(text: str) -> np.ndarray:
    """
    Embed one text into a L2-normalised vector using the MAIN model.
    """
    vec = _MODEL_MAIN.encode([text], normalize_embeddings=True)[0]
    return np.asarray(vec, dtype=np.float32)


def embed_text_alt(text: str) -> np.ndarray:
    """
    Embed one text into a L2-normalised vector using the ALT model.
    """
    vec = _MODEL_ALT.encode([text], normalize_embeddings=True)[0]
    return np.asarray(vec, dtype=np.float32)


def embed_text(text: str) -> np.ndarray:
    """
    Embed one text into a L2-normalised vector.
    This function is now replaced with model-specific functions.
    """
    vec = _MODEL.encode([text], normalize_embeddings=True)[0]
    return np.asarray(vec, dtype=np.float32)


def cosine_sim_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """
    Cosine similarity between each row of a and each row of b.
    Assumes rows are already L2-normalised.
    """
    return a @ b.T


# ─────────────────────────────────────────────────────────
#  Player embedding structure
# ─────────────────────────────────────────────────────────

@dataclass
class PlayerEmbedding:
    pid: int
    name: str
    position: str       # FPL-style codes: GK, DEF, MID, FWD
    team: str
    goals: int
    assists: int
    total_points: int

    # Two different embedding vectors
    vector_main: List[float]   # MiniLM (MAIN)
    vector_alt: List[float]    # MPNet (ALT)

    # Scores
    score: float = 0.0         # final combined score (what UI uses)
    score_main: float = 0.0    # semantic score from MAIN model
    score_alt: float = 0.0     # semantic score from ALT model


# ─────────────────────────────────────────────────────────
#  Fetch player stats from KG
# ─────────────────────────────────────────────────────────

_client = Neo4jClient()


def _fetch_players_from_kg() -> List[Dict[str, Any]]:
    """
    Fetch players with basic aggregated stats so embeddings can encode
    something about “scores”, “assists”, etc.

    We infer each player's main team as the club they appear for most often
    in fixtures (unless you have an explicit PLAYS_FOR relationship).
    """
    query = """
    MATCH (p:Player)-[:PLAYS_AS]->(pos:Position)
    OPTIONAL MATCH (p)-[r:PLAYED_IN]->(f:Fixture)
           -[:HAS_HOME_TEAM|:HAS_AWAY_TEAM]->(t:Team)
    WITH p, pos,
         collect(t.name) AS team_list,
         sum(coalesce(r.goals_scored, 0))    AS goals,
         sum(coalesce(r.assists, 0))         AS assists,
         sum(coalesce(r.total_points, 0))    AS total_points
    UNWIND team_list AS team_name
    WITH p, pos, goals, assists, total_points, team_name, count(*) AS appearances
    ORDER BY appearances DESC
    WITH p, pos, goals, assists, total_points, collect(team_name)[0] AS main_team
    RETURN id(p) AS pid,
           p.player_name          AS name,
           pos.name               AS position,
           coalesce(main_team, 'Unknown') AS team,
           goals,
           assists,
           total_points
    """
    rows = _client.run_query(query)
    return rows


# ─────────────────────────────────────────────────────────
#  Build embedding index
# ─────────────────────────────────────────────────────────
def _build_player_index() -> List[PlayerEmbedding]:
    rows = _fetch_players_from_kg()  # your existing KG fetch
    index: List[PlayerEmbedding] = []

    print(f"[embedding_retrieval] Building embeddings for {len(rows)} players...")

    if not rows:
        print("[embedding_retrieval] WARNING: No players found in KG.")
        return []

    descriptions: List[str] = []
    meta: List[tuple] = []  # (pid, name, pos, team, goals, assists, total_points)

    for row in rows:
        name = row["name"]
        pos = row["position"]
        team = row["team"]
        goals = int(row.get("goals") or 0)
        assists = int(row.get("assists") or 0)
        total_points = int(row.get("total_points") or 0)

        desc = (
            f"{name} is a {pos} for {team}. They scored {goals} goals and "
            f"provided {assists} assists with {total_points} total FPL points."
        )

        descriptions.append(desc)
        meta.append((row["pid"], name, pos, team, goals, assists, total_points))

    # Encode all descriptions in one batch with BOTH models (L2-normalised)
    vectors_main = _MODEL_MAIN.encode(
        descriptions,
        convert_to_numpy=True,
        normalize_embeddings=True,
    )
    vectors_alt = _MODEL_ALT.encode(
        descriptions,
        convert_to_numpy=True,
        normalize_embeddings=True,
    )

    for (pid, name, pos, team, goals, assists, total_points), vec_main, vec_alt in zip(
        meta, vectors_main, vectors_alt
    ):
        index.append(
            PlayerEmbedding(
                pid=pid,
                name=name,
                position=pos,
                team=team,
                goals=goals,
                assists=assists,
                total_points=total_points,
                vector_main=vec_main.tolist(),
                vector_alt=vec_alt.tolist(),
            )
        )

    print("[embedding_retrieval] Player embedding index built for TWO models.")
    return index


# Global index + optional matrix (not strictly needed for current code)
_PLAYER_INDEX: List[PlayerEmbedding] = _build_player_index()

if _PLAYER_INDEX:
    _PLAYER_MATRIX_MAIN = np.stack([p.vector_main for p in _PLAYER_INDEX], axis=0)
    _PLAYER_MATRIX_ALT = np.stack([p.vector_alt for p in _PLAYER_INDEX], axis=0)
else:
    # assuming MiniLM-L6 and MPNet dimensions; will be overwritten by actual models
    _PLAYER_MATRIX_MAIN = np.empty((0, 384), dtype=np.float32)
    _PLAYER_MATRIX_ALT = np.empty((0, 768), dtype=np.float32)


# ─────────────────────────────────────────────────────────
#  Semantic Player Search (Experiment 2 Retrieval)
# ─────────────────────────────────────────────────────────

def semantic_player_search(
    user_query: str,
    team_name: str = None,
    position: str = None,
    top_k: int = 5,
    embedding_model: str = "main",  # "main" | "alt" | "both"
) -> List[PlayerEmbedding]:

    """
    Semantic player search using sentence-transformers + stat-aware scoring.

    Improvements:
      - Stronger team + position filtering
      - Query-dependent weighting for goals / assists / points
      - Early exit for fixture-like questions (let Cypher handle fixtures)
    """

    if not _PLAYER_INDEX:
        print("[DEBUG] semantic_player_search: _PLAYER_INDEX is empty, returning [].")
        return []

    q_raw = user_query.strip()
    q_lower = q_raw.lower()

    # 0) If it looks like a fixture/schedule question, skip player search entirely
    fixture_words = [
        "fixture", "fixtures", "schedule", "gameweek", "gw",
        "next match", "next game", "play against", "plays against",
        "kickoff", "kick-off",
    ]
    if any(w in q_lower for w in fixture_words):
        print("[DEBUG] semantic_player_search: looks like fixture query, returning [].")
        return []

    # Base query vector
    # Base query vectors for each model
    use_main = embedding_model in ("main", "both")
    use_alt = embedding_model in ("alt", "both")

    q_vec_main = embed_text_main(q_raw) if use_main else None
    q_vec_alt = embed_text_alt(q_raw) if use_alt else None

    # ───────────────────────────────────────────────────
    # 1) TEAM DETECTION
    # ───────────────────────────────────────────────────
    TEAM_SYNONYMS: Dict[str, List[str]] = {
        "Arsenal": ["arsenal"],
        "Man City": ["man city", "manchester city", "city"],
        "Man Utd": ["man utd", "manchester united", "manchester utd"],
        "Spurs": ["spurs", "tottenham"],
        "Liverpool": ["liverpool"],
        "Chelsea": ["chelsea"],
        "Newcastle": ["newcastle", "newcastle united"],
        "Aston Villa": ["aston villa", "villa"],
        "West Ham": ["west ham", "west ham united"],
        "Brighton": ["brighton", "brighton & hove albion"],
        "Brentford": ["brentford"],
        "Fulham": ["fulham"],
        "Crystal Palace": ["crystal palace", "palace"],
        "Leicester": ["leicester", "leicester city"],
        "Everton": ["everton"],
        "Leeds": ["leeds", "leeds united"],
        "Bournemouth": ["bournemouth", "afc bournemouth"],
        "Wolves": ["wolves", "wolverhampton"],
    }

    detected_team: Optional[str] = None

    if team_name:
        detected_team = team_name
    else:
        for canonical, variants in TEAM_SYNONYMS.items():
            if any(v in q_lower for v in variants):
                detected_team = canonical
                break

    # ───────────────────────────────────────────────────
    # 2) POSITION DETECTION (map to FPL codes)
    # ───────────────────────────────────────────────────
    POS_KEYWORDS: Dict[str, str] = {
        # Goalkeepers
        "goalkeeper": "GKP",
        "keeper": "GKP",
        "gk": "GKP",
        "goalie": "GKP",

        # Defenders
        "defender": "DEF",
        "centre back": "DEF",
        "center back": "DEF",
        "fullback": "DEF",
        "full-back": "DEF",
        "attacking fullback": "DEF",
        "wingback": "DEF",
        "wing-back": "DEF",

        # Midfielders
        "midfielder": "MID",
        "midfield": "MID",
        "winger": "MID",
        "playmaker": "MID",

        # Forwards
        "striker": "FWD",
        "forward": "FWD",
        "attacker": "FWD",
        "number 9": "FWD",
        "no 9": "FWD",
    }

    detected_pos: Optional[str] = None

    if position:
        # Assume caller passed an FPL-style code already or close to it
        pos_upper = position.upper()
        if pos_upper in {"GKP", "DEF", "MID", "FWD"}:
            detected_pos = pos_upper
        elif pos_upper == "GK":
            detected_pos = "GKP"
        else:
            detected_pos = pos_upper
    else:
        for phrase, code in POS_KEYWORDS.items():
            if phrase in q_lower:
                detected_pos = code
                break

    # ───────────────────────────────────────────────────
    # 3) Filter candidates by TEAM / POSITION
    # ───────────────────────────────────────────────────
    candidates: List[PlayerEmbedding] = list(_PLAYER_INDEX)

    # Team filter (hard if it leaves >0)
    if detected_team:
        before = len(candidates)
        filtered = [p for p in candidates if p.team.lower() == detected_team.lower()]
        print(f"[DEBUG] Team filter '{detected_team.lower()}': {before} → {len(filtered)} candidates")
        if filtered:
            candidates = filtered
        else:
            print("[DEBUG] Team filter yielded 0 players, keeping global pool.")

    # Position filter (hard if it leaves >0)
    if detected_pos:
        before = len(candidates)
        filtered = [p for p in candidates if p.position.upper() == detected_pos]
        print(f"[DEBUG] Pos filter '{detected_pos}': {before} → {len(filtered)} candidates")
        if filtered:
            candidates = filtered
        else:
            print("[DEBUG] Position filter yielded 0 players, keeping global pool.")

    if not candidates:
        print("[DEBUG] No candidates after filters, falling back to full index.")
        candidates = list(_PLAYER_INDEX)

    # ───────────────────────────────────────────────────
    # 4) Decide which stat to emphasise
    # ───────────────────────────────────────────────────
    wants_goals = any(
        w in q_lower
        for w in ["goal", "goals", "score", "scorer", "striker", "forward", "attacker"]
    )
    wants_assists = any(
        w in q_lower
        for w in ["assist", "assists", "creator", "creative", "chance", "chances"]
    )
    wants_points = any(
        w in q_lower
        for w in ["points", "total points", "overall points", "highest scoring"]
    )

    # Example: "scores and assists" → both
    if "scores and assists" in q_lower or ("scores" in q_lower and "assists" in q_lower):
        wants_goals = True
        wants_assists = True

    # If nothing explicit, default to total FPL points
    if not (wants_goals or wants_assists or wants_points):
        wants_points = True

    # Normalisation denominators (avoid division by zero)
    max_goals = max((p.goals for p in candidates), default=0) or 1
    max_assists = max((p.assists for p in candidates), default=0) or 1
    max_points = max((p.total_points for p in candidates), default=0) or 1

    print(f"[DEBUG] Max stats - Goals: {max_goals}, Assists: {max_assists}, Points: {max_points}")
    print(
        f"[DEBUG] Query intent - wants_goals: {wants_goals}, "
        f"wants_assists: {wants_assists}, wants_points: {wants_points}"
    )

    # Choose weights for semantic vs stats
    if wants_goals and not wants_assists and not wants_points:
        # pure goal machine
        w_sem, w_g, w_a, w_pts = 0.35, 0.5, 0.1, 0.05
    elif wants_assists and not wants_goals and not wants_points:
        # creative playmaker
        w_sem, w_g, w_a, w_pts = 0.35, 0.05, 0.5, 0.1
    elif wants_goals and wants_assists and not wants_points:
        # "scores and assists" type
        w_sem, w_g, w_a, w_pts = 0.3, 0.35, 0.35, 0.0
    else:
        # general "best" → favour points, keep others
        w_sem, w_g, w_a, w_pts = 0.4, 0.2, 0.15, 0.25

    # ───────────────────────────────────────────────────
    # 5) Score players = semantic (1 or 2 models) + stat-based
    # ───────────────────────────────────────────────────
    results: List[PlayerEmbedding] = []

    # For normalising semantic scores per query
    sims_main: List[float] = []
    sims_alt: List[float] = []

    # First pass: compute semantic-only scores per model
    for p in candidates:
        sim_main = 0.0
        sim_alt = 0.0

        if use_main:
            vec_m = np.asarray(p.vector_main, dtype=np.float32)
            sim_main = float(np.dot(q_vec_main, vec_m))
        if use_alt:
            vec_a = np.asarray(p.vector_alt, dtype=np.float32)
            sim_alt = float(np.dot(q_vec_alt, vec_a))

        p.score_main = sim_main
        p.score_alt = sim_alt

        sims_main.append(sim_main)
        sims_alt.append(sim_alt)

    # Normalise semantic similarities to [0,1] per model for fair combination
    max_sim_main = max(sims_main) if use_main and sims_main else 1.0
    max_sim_alt = max(sims_alt) if use_alt and sims_alt else 1.0

    for p in candidates:
        sem_main_norm = (p.score_main / max_sim_main) if (use_main and max_sim_main > 0) else 0.0
        sem_alt_norm = (p.score_alt / max_sim_alt) if (use_alt and max_sim_alt > 0) else 0.0

        # Decide final semantic signal
        if embedding_model == "main":
            sem_signal = sem_main_norm
        elif embedding_model == "alt":
            sem_signal = sem_alt_norm
        else:  # "both" → simple average (can later tune weights)
            sem_signal = 0.5 * sem_main_norm + 0.5 * sem_alt_norm

        # Stat normalisation (you already have max_goals, max_assists, max_points)
        g_norm = p.goals / max_goals if max_goals else 0.0
        a_norm = p.assists / max_assists if max_assists else 0.0
        pts_norm = p.total_points / max_points if max_points else 0.0

        score = (
            w_sem * sem_signal +
            w_g * g_norm +
            w_a * a_norm +
            w_pts * pts_norm
        )

        # Extra safety: if we *detected* pos/team but didn't filter, penalise mismatches
        if detected_pos and p.position.upper() != detected_pos:
            score *= 0.35  # heavy penalty for wrong position

        if detected_team and p.team.lower() != detected_team.lower():
            score *= 0.2   # heavy penalty for wrong team

        p.score = score
        results.append(p)


    # Sort and return top_k
    results.sort(key=lambda x: x.score, reverse=True)
    top = results[:top_k]

    if detected_team:
        print(f"[DEBUG] Top results team distribution for '{detected_team}':")
        for r in top:
            print(f"  - {r.name} ({r.position}, {r.team}) similarity={r.score:.3f}")

    return top
