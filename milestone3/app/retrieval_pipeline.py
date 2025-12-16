from __future__ import annotations

from typing import Any, Dict, List, Literal

from .intents import classify_intent
from .entities import extract_entities
from .cypher_templates import build_baseline_query
from .embedding_retrieval import semantic_player_search
from .neo4j_client import Neo4jClient
from .budget_optimizer import optimize_squad_budget, format_squad_for_render

Mode = Literal["baseline", "embedding", "hybrid"]


# ------------------------------
# Hybrid utilities
# ------------------------------
def _norm_name(name: Any) -> str:
    if not name:
        return ""
    return str(name).strip().lower()


def _build_hybrid_player_ranking(
    baseline_results: List[Dict[str, Any]],
    embedding_players: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Combine baseline (Cypher) rows and embedding candidates into a single
    hybrid ranking per player name.

    - Baseline contribution: total_points (or points)
    - Embedding contribution: `score` from semantic_player_search

    Returns: list of merged player dicts sorted by hybrid_score desc.
    """

    if not baseline_results or not embedding_players:
        return []

    # 1) Build map from player name → baseline points
    baseline_map: Dict[str, float] = {}
    for row in baseline_results:
        name = row.get("player") or row.get("name")
        if not name:
            continue

        pts = row.get("total_points") or row.get("points") or 0
        try:
            pts = float(pts)
        except Exception:
            pts = 0.0

        key = _norm_name(name)

        # keep max points per name if multiple rows
        baseline_map[key] = max(baseline_map.get(key, 0.0), pts)

    if not baseline_map:
        return []

    max_baseline_pts = max(baseline_map.values()) or 1.0

    # 2) Normalise embedding scores
    embed_scores = [float(p.get("score") or 0.0) for p in embedding_players]
    max_embed_score = max(embed_scores) if embed_scores else 1.0
    if max_embed_score == 0:
        max_embed_score = 1.0

    hybrid_list: List[Dict[str, Any]] = []

    for p in embedding_players:
        name = p.get("name") or p.get("player")
        key = _norm_name(name)

        embed_raw = float(p.get("score") or 0.0)
        embed_norm = embed_raw / max_embed_score

        base_pts = baseline_map.get(key, 0.0)
        base_norm = base_pts / max_baseline_pts if max_baseline_pts > 0 else 0.0

        # Weighting: tuneable (0.6 semantic / 0.4 baseline stats)
        hybrid_score = 0.6 * embed_norm + 0.4 * base_norm

        merged = dict(p)
        merged["hybrid_score"] = hybrid_score
        merged["baseline_points"] = base_pts
        hybrid_list.append(merged)

    # 3) Sort by hybrid_score descending
    hybrid_list.sort(key=lambda x: x.get("hybrid_score", 0.0), reverse=True)
    return hybrid_list


# ------------------------------
# Main retrieval function
# ------------------------------
def run_retrieval(
    question: str,
    mode: str,
    client: Neo4jClient,
    embedding_model: str = "main",  # "main" or "alt" or "both"
) -> Dict[str, Any]:
    """
    Main retrieval orchestrator with budget optimization for squad builder

    Args:
        question: User's natural language query
        mode: "baseline", "embedding", or "hybrid"
        client: Neo4j database client
        embedding_model: Model to use for embedding search: "main", "alt", or "both"

    Returns:
        Dict containing retrieval results based on mode
    """
    intent = classify_intent(question)
    entities = extract_entities(question)

    # ============================================
    # BASELINE: Cypher-based retrieval
    # ============================================
    baseline_ctx = None
    if mode in ("baseline", "hybrid"):
        cypher_query, params = build_baseline_query(intent, entities)
        raw_results = client.run_query(cypher_query, params)
        results_list = [dict(record) for record in raw_results]

        # BUDGET OPTIMIZATION FOR SQUAD BUILDER
        if intent.value == "squad_builder":
            budget = params.get("budget", 100)
            optimized_squad = optimize_squad_budget(results_list, budget)
            formatted_results = format_squad_for_render(optimized_squad)

            baseline_ctx = {
                "mode": "baseline",
                "intent": intent,
                "entities": entities,
                "cypher": cypher_query,
                "params": params,
                "results": formatted_results,  # structured squad
                "raw_players": results_list,   # flat list for debugging
            }
        else:
            baseline_ctx = {
                "mode": "baseline",
                "intent": intent,
                "entities": entities,
                "cypher": cypher_query,
                "params": params,
                "results": results_list,
            }

    # ============================================
    # EMBEDDING: Semantic player search
    # ============================================
    embed_ctx = None
    if mode in ("embedding", "hybrid"):
        players = semantic_player_search(question, top_k=10, embedding_model=embedding_model)

        players_json: List[Dict[str, Any]] = []
        for p in players:
            players_json.append(
                {
                    "pid": p.pid,
                    "name": p.name,
                    "team": p.team,
                    "position": p.position,
                    "goals": p.goals,
                    "assists": p.assists,
                    "total_points": p.total_points,
                    "score": getattr(p, "score", None),
                }
            )

        embed_ctx = {
            "mode": "embedding",
            "query": question,
            "players": players_json,
        }

    # ============================================
    # RETURN based on mode
    # ============================================
    if mode == "baseline":
        return baseline_ctx  # type: ignore[return-value]

    if mode == "embedding":
        return embed_ctx  # type: ignore[return-value]

    # hybrid
    hybrid_players: List[Dict[str, Any]] = []

    # Only build hybrid ranking if:
    # - baseline exists
    # - embedding exists
    # - baseline results look like a FLAT player list (not squad structured list)
    if baseline_ctx and embed_ctx:
        baseline_results = baseline_ctx.get("results", [])
        embedding_players = embed_ctx.get("players", [])

        is_squad_structure = (
            isinstance(baseline_results, list)
            and len(baseline_results) > 0
            and isinstance(baseline_results[0], dict)
            and "position" in baseline_results[0]
            and "top_players" in baseline_results[0]
        )

        if not is_squad_structure:
            hybrid_players = _build_hybrid_player_ranking(
                baseline_results=baseline_results,
                embedding_players=embedding_players,
            )

    return {
        "mode": "hybrid",
        "baseline": baseline_ctx,
        "embedding": embed_ctx,
        "hybrid_players": hybrid_players,
    }
