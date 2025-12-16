from typing import Dict, Any, Tuple, Optional
from .intents import Intent

"""
Cypher templates for the FPL Graph-RAG baseline
ADAPTED TO YOUR MILESTONE 2 SCHEMA.

Assumed schema (based on your queries):

- (p:Player {player_name})
- (p)-[:PLAYS_AS]->(pos:Position {name})    // GK, DEF, MID, FWD
- (p)-[r:PLAYED_IN]->(f:Fixture)
- (s:Season {season_name})-[:HAS_GW]->(g:Gameweek)-[:HAS_FIXTURE]->(f:Fixture)
- (f)-[:HAS_HOME_TEAM|:HAS_AWAY_TEAM]->(t:Team {name})

Stats on r:PLAYED_IN:
- r.minutes, r.assists, r.penalties_missed, r.own_goals,
  r.yellow_cards, r.red_cards, r.goals_scored, r.clean_sheets,
  r.goals_conceded, r.total_points, r.penalties_saved, r.saves

You can tweak property names if any are slightly different.
"""


# ========== 1) TOP PLAYERS BY STAT + POSITION + SEASON ==========

def q_top_players_by_stat(entities: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """
    Example questions:
    - "Top forwards in 2022-23 by total points"
    - "Best midfielders this season by goals"
    - "most saves in last 5 gameweeks of 2021-22"
    """
    stat = entities.get("stat") or "total_points"   # total_points, goals_scored, assists, saves...
    position = entities.get("position")            # 'FWD','MID','DEF','GK'
    season = entities.get("season")                # e.g. 2022, or None
    gameweek_start = entities.get("gameweek_start")
    gameweek_end = entities.get("gameweek_end")

    # we will map season integer like 2022 -> '2022-23' if you want
    season_name = None
    if season is not None:
        # naive mapping: 2022 -> "2022-23"
        season_name = f"{season}-{(season + 1) % 100:02d}"

    params: Dict[str, Any] = {}
    where_pos = ""
    where_season = ""
    where_gameweek = ""

    if position:
        where_pos = "AND pos.name = $position"
        params["position"] = position

    if season_name:
        where_season = "AND s.season_name = $season_name"
        params["season_name"] = season_name

    if gameweek_start and gameweek_end:
        where_gameweek = "AND g.gw_number >= $gw_start AND g.gw_number <= $gw_end"
        params["gw_start"] = gameweek_start
        params["gw_end"] = gameweek_end

    # stat is on PLAYED_IN rel: r.<field>
    query = f"""
    MATCH (s:Season)-[:HAS_GW]->(g:Gameweek)-[:HAS_FIXTURE]->(f:Fixture)
    MATCH (p:Player)-[:PLAYS_AS]->(pos:Position)
    MATCH (p)-[r:PLAYED_IN]->(f)
    WHERE r.{stat} IS NOT NULL
      {where_pos}
      {where_season}
      {where_gameweek}
    WITH p, pos, sum(r.{stat}) AS stat_sum, sum(r.total_points) AS total_points_sum
    RETURN p.player_name AS player,
           pos.name AS position,
           stat_sum      AS stat_value,
           total_points_sum AS total_points
    ORDER BY stat_value DESC
    LIMIT 10
    """

    return query, params


# ========== 2) TEAM FIXTURES FOR A SEASON ==========

def q_team_fixtures(entities: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """
    Example question:
    - "Show me the fixtures for Tottenham"
    - "Fixtures for Arsenal in 2022-23"
    - "Liverpool fixtures in 2022-23"
    """
    team_name = entities.get("team_name")
    season = entities.get("season")

    season_name = None
    if season is not None:
        season_name = f"{season}-{(season + 1) % 100:02d}"

    params: Dict[str, Any] = {}
    where_season = ""
    where_team = ""

    if season_name:
        where_season = "AND s.season_name = $season_name"
        params["season_name"] = season_name

    if team_name:
        # team can be either home or away
        where_team = "AND (home.name = $team_name OR away.name = $team_name)"
        params["team_name"] = team_name

    query = f"""
    MATCH (s:Season)-[:HAS_GW]->(g:Gameweek)-[:HAS_FIXTURE]->(f:Fixture)
    MATCH (f)-[:HAS_HOME_TEAM]->(home:Team)
    MATCH (f)-[:HAS_AWAY_TEAM]->(away:Team)
    WHERE 1=1
      {where_season}
      {where_team}
    RETURN s.season_name    AS season,
           g.gw_number      AS gameweek,
           f.fixture_number AS fixture_number,
           f.kickoff_time   AS kickoff_time,
           home.name        AS home_team,
           away.name        AS away_team
    ORDER BY season, gameweek, kickoff_time
    LIMIT 20
    """

    return query, params



# ========== 3) BASIC PLAYER SEASON STATS (AGGREGATED) ==========

def q_player_season_stats(entities: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """
    Example:
    - "How many goals did Haaland score in 2022/23?"
    - "Show me Salah season stats in 2021-22"
    """
    player_name = entities.get("player_name")  # we'll fill this later via fuzzy match
    season = entities.get("season")
    season_name = None
    if season is not None:
        season_name = f"{season}-{(season + 1) % 100:02d}"

    params: Dict[str, Any] = {}
    where_player = ""
    where_season = ""

    if player_name:
        where_player = "AND toLower(p.player_name) CONTAINS toLower($player_name)"
        params["player_name"] = player_name

    if season_name:
        where_season = "AND s.season_name = $season_name"
        params["season_name"] = season_name

    query = f"""
    MATCH (s:Season)-[:HAS_GW]->(g:Gameweek)-[:HAS_FIXTURE]->(f:Fixture)
    MATCH (p:Player)-[r:PLAYED_IN]->(f)
    WHERE 1=1
      {where_player}
      {where_season}
    WITH p, s,
         sum(r.total_points)    AS total_points,
         sum(r.goals_scored)    AS goals,
         sum(r.assists)         AS assists,
         sum(r.minutes)         AS minutes,
         sum(r.clean_sheets)    AS clean_sheets,
         sum(r.goals_conceded)  AS goals_conceded,
         sum(r.saves)           AS saves
    RETURN p.player_name    AS player,
           s.season_name    AS season,
           total_points,
           goals,
           assists,
           minutes,
           clean_sheets,
           goals_conceded,
           saves
    ORDER BY s.season_name DESC
    LIMIT 5
    """

    return query, params


# ========== 4) PLAYER WITH MAX POINTS IN A SEASON (YOUR QUERY 4) ==========

def q_max_points_in_season(season_name: str) -> Tuple[str, Dict[str, Any]]:
    """
    Reuses your 'Query 4' from Milestone 2.
    """
    params = {"season_name": season_name}
    query = """
    MATCH (s:Season {season_name: $season_name})-[:HAS_GW]->(:Gameweek)-[:HAS_FIXTURE]->(f:Fixture)
    MATCH (p:Player)-[r:PLAYED_IN]->(f)
    WITH p, r
    ORDER BY r.total_points DESC
    LIMIT 1
    RETURN p.player_name AS player, r.total_points AS max_points
    """
    return query, params


# ========== 5) TOTAL NUMBER OF GAMEWEEKS (YOUR QUERY 1) ==========

def q_total_gameweeks() -> Tuple[str, Dict[str, Any]]:
    query = """
    MATCH (g:Gameweek)
    RETURN count(g) AS total_gameweeks
    """
    return query, {}


# ========== 6) TOTAL NUMBER OF PLAYERS (YOUR QUERY 2) ==========

def q_total_players() -> Tuple[str, Dict[str, Any]]:
    query = """
    MATCH (p:Player)
    RETURN count(p) AS total_players
    """
    return query, {}


# ========== 7) TEAMS PRESENT IN ONE SEASON BUT NOT ANOTHER (YOUR QUERY 3) ==========

def q_teams_missing_in_next_season(prev_season: str, next_season: str) -> Tuple[str, Dict[str, Any]]:
    params = {"prev_season": prev_season, "next_season": next_season}
    query = """
    MATCH (s1:Season {season_name: $prev_season})-[:HAS_GW]->(:Gameweek)-[:HAS_FIXTURE]->(f1:Fixture)
          -[:HAS_HOME_TEAM|:HAS_AWAY_TEAM]->(t:Team)
    WITH DISTINCT t.name AS team_1
    MATCH (s2:Season {season_name: $next_season})-[:HAS_GW]->(:Gameweek)-[:HAS_FIXTURE]->(f2:Fixture)
          -[:HAS_HOME_TEAM|:HAS_AWAY_TEAM]->(t2:Team)
    WITH collect(DISTINCT t2.name) AS teams_2, collect(DISTINCT team_1) AS teams_1
    UNWIND teams_1 AS tname
    WITH tname, teams_2
    WHERE NOT tname IN teams_2
    RETURN collect(tname) AS missing_in_next
    """
    return query, params


# ========== 8) ALL MATCHES PLAYED BY A PLAYER NAME (YOUR QUERY 5) ==========

def q_matches_for_player_name_fragment(name_fragment: str) -> Tuple[str, Dict[str, Any]]:
    params = {"frag": name_fragment.lower()}
    query = """
    MATCH (p:Player)
    WHERE toLower(p.player_name) CONTAINS $frag
    MATCH (p)-[r:PLAYED_IN]->(f:Fixture)
    WHERE r.minutes > 0
    WITH collect(DISTINCT p.player_name) AS name_variants_found,
         collect(DISTINCT f) AS fixtures
    RETURN name_variants_found,
           size(fixtures) AS total_matches
    """
    return query, params


# ========== 9) LIST PLAYERS BY TEAM + POSITION ==========

def q_players_by_team_and_position(entities: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """
    Example: "Which players played for Arsenal as midfielders?"
    """
    team_name = entities.get("team_name")
    position = entities.get("position")

    params: Dict[str, Any] = {}
    where_team = ""
    where_pos = ""

    if team_name:
        where_team = "AND (home.name = $team_name OR away.name = $team_name)"
        params["team_name"] = team_name

    if position:
        where_pos = "AND pos.name = $position"
        params["position"] = position

    query = f"""
    MATCH (p:Player)-[:PLAYS_AS]->(pos:Position)
    MATCH (p)-[r:PLAYED_IN]->(f:Fixture)
    MATCH (f)-[:HAS_HOME_TEAM]->(home:Team)
    MATCH (f)-[:HAS_AWAY_TEAM]->(away:Team)
    WHERE r.minutes > 0
      {where_team}
      {where_pos}
    WITH p, pos, 
         CASE WHEN home.name = $team_name THEN home.name ELSE away.name END AS team,
         sum(coalesce(r.total_points, 0)) AS total_points
    RETURN DISTINCT p.player_name AS player,
           team,
           pos.name      AS position,
           total_points
    ORDER BY total_points DESC
    LIMIT 20
    """

    return query, params



# ========== 10) GENERIC FALLBACK QUERY (LIST SOME PLAYERS) ==========

def q_generic_player_list() -> Tuple[str, Dict[str, Any]]:
    query = """
    MATCH (p:Player)
    RETURN p.player_name AS player
    LIMIT 20
    """
    return query, {}


# ========== MASTER DISPATCHER FOR BASELINE ==========

def build_baseline_query(intent: Intent, entities: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """
    Chooses which Cypher query to use based on the classified intent and extracted entities.
    You will call this from retrieval_baseline.py.
    
    Args:
        intent: Intent enum value (e.g., Intent.PLAYER_RECOMMENDATION)
        entities: Dictionary of extracted entities (team_name, position, season, etc.)
    
    Returns:
        Tuple of (cypher_query, parameters)
    """

    # Convert Intent enum to string if needed
    intent_value = intent.value if isinstance(intent, Intent) else intent

    if intent_value == "player_recommendation":
        return q_top_players_by_stat(entities)

    if intent_value == "fixture_query":
        return q_team_fixtures(entities)

    if intent_value == "player_performance":
        return q_player_season_stats(entities)

    if intent_value == "entity_search":
        # "Which players played for Arsenal as midfielders?"
        return q_players_by_team_and_position(entities)

    if intent_value == "team_query":
        return q_team_fixtures(entities)

    if intent_value == "gameweek_query":
        return q_top_players_by_stat(entities)

    if intent_value == "season_query":
        return q_top_players_by_stat(entities)

    if intent_value == "position_query":
        return q_players_by_team_and_position(entities)

    if intent_value == "comparison_query":
        return q_player_season_stats(entities)

    # Final fallback: just list some players
    return q_generic_player_list()



# ========== 11) CAPTAIN RECOMMENDATION FOR GAMEWEEK ==========

def q_captain_recommendation(entities: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """
    Example: "Best captain for gameweek 10 in 2022-23"
    Returns top 5 players by total_points in that gameweek
    """
    gameweek = entities.get("gameweek")
    season = entities.get("season")
    
    season_name = None
    if season is not None:
        season_name = f"{season}-{(season + 1) % 100:02d}"

    params: Dict[str, Any] = {}
    where_season = ""
    where_gameweek = ""

    if season_name:
        where_season = "AND s.season_name = $season_name"
        params["season_name"] = season_name

    if gameweek:
        where_gameweek = "AND g.gw_number = $gameweek"
        params["gameweek"] = gameweek

    query = f"""
    MATCH (s:Season)-[:HAS_GW]->(g:Gameweek)-[:HAS_FIXTURE]->(f:Fixture)
    MATCH (p:Player)-[:PLAYS_AS]->(pos:Position)
    MATCH (p)-[r:PLAYED_IN]->(f)
    WHERE r.total_points > 0
      {where_season}
      {where_gameweek}
    WITH p, pos,
         sum(r.total_points) AS total_points,
         sum(r.goals_scored) AS goals,
         sum(r.assists) AS assists,
         sum(r.minutes) AS minutes
    WHERE minutes > 60
    RETURN p.player_name AS player,
           pos.name AS position,
           total_points,
           goals,
           assists
    ORDER BY total_points DESC
    LIMIT 5
    """

    return query, params


# ========== 12) BEST SQUAD BUILDER (100M BUDGET) - FIXED ==========

# Find the q_squad_builder function and replace it with this:

def q_squad_builder(entities: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """
    Build optimal 15-player squad - FALLBACK without requiring 'value' property
    Uses estimated prices based on total_points
    """
    season = entities.get("season")
    budget = entities.get("budget") or 100
    
    season_name = None
    if season is not None:
        season_name = f"{season}-{(season + 1) % 100:02d}"

    params: Dict[str, Any] = {"budget": budget}
    where_season = ""

    if season_name:
        where_season = "AND s.season_name = $season_name"
        params["season_name"] = season_name

    # FALLBACK: Don't require p.value, estimate from points
    query = f"""
    MATCH (s:Season)-[:HAS_GW]->(:Gameweek)-[:HAS_FIXTURE]->(f:Fixture)
    MATCH (p:Player)-[:PLAYS_AS]->(pos:Position)
    MATCH (p)-[r:PLAYED_IN]->(f)
    WHERE r.total_points IS NOT NULL
      {where_season}
    WITH p, pos,
         sum(r.total_points) AS total_points,
         sum(r.goals_scored) AS goals,
         sum(r.assists) AS assists,
         count(DISTINCT f) AS games_played
    WHERE total_points > 30 
      AND games_played >= 10
    
    // Estimate realistic prices based on points
    WITH pos.name AS position,
         p.player_name AS player,
         total_points,
         goals,
         assists,
         CASE pos.name
           WHEN 'GK' THEN 
             CASE 
               WHEN total_points > 150 THEN 5.5
               WHEN total_points > 120 THEN 5.0
               WHEN total_points > 90 THEN 4.5
               ELSE 4.0
             END
           WHEN 'DEF' THEN
             CASE
               WHEN total_points > 170 THEN 7.5
               WHEN total_points > 140 THEN 6.5
               WHEN total_points > 110 THEN 5.5
               WHEN total_points > 80 THEN 5.0
               ELSE 4.5
             END
           WHEN 'MID' THEN
             CASE
               WHEN total_points > 250 THEN 13.0
               WHEN total_points > 200 THEN 10.5
               WHEN total_points > 170 THEN 9.0
               WHEN total_points > 140 THEN 7.5
               WHEN total_points > 110 THEN 6.5
               ELSE 5.5
             END
           WHEN 'FWD' THEN
             CASE
               WHEN total_points > 250 THEN 12.5
               WHEN total_points > 200 THEN 10.0
               WHEN total_points > 160 THEN 8.5
               WHEN total_points > 130 THEN 7.5
               WHEN total_points > 100 THEN 6.5
               ELSE 5.5
             END
           ELSE 5.0
         END AS price
    
    WITH position, player, total_points, goals, assists, price,
         toFloat(total_points) / price AS value_ratio
    
    RETURN position, player, total_points, goals, assists, price, value_ratio
    ORDER BY position, value_ratio DESC
    """

    return query, params



"""
Budget-constrained squad builder using greedy optimization
"""

from typing import List, Dict, Any




# ========== MASTER DISPATCHER FOR BASELINE ==========

def build_baseline_query(intent: Intent, entities: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """
    Chooses which Cypher query to use based on the classified intent and extracted entities.
    """
    intent_value = intent.value if isinstance(intent, Intent) else intent

    # NEW: Captain and Squad handlers
    if intent_value == "captain_query":
        return q_captain_recommendation(entities)

    if intent_value == "squad_builder":
        return q_squad_builder(entities)

    # Existing handlers
    if intent_value == "player_recommendation":
        return q_top_players_by_stat(entities)

    if intent_value == "fixture_query":
        return q_team_fixtures(entities)

    if intent_value == "player_performance":
        return q_player_season_stats(entities)

    if intent_value == "entity_search":
        return q_players_by_team_and_position(entities)

    if intent_value == "team_query":
        return q_team_fixtures(entities)

    if intent_value == "gameweek_query":
        return q_top_players_by_stat(entities)

    if intent_value == "season_query":
        return q_top_players_by_stat(entities)

    if intent_value == "position_query":
        return q_players_by_team_and_position(entities)

    if intent_value == "comparison_query":
        return q_player_season_stats(entities)

    # Final fallback
    return q_generic_player_list()