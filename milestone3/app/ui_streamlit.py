from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List
import hashlib
import html

import streamlit as st
import plotly.graph_objects as go
import plotly.express as px

# ────────────────────────────────────────────────────────────
# 1. Ensure Python can import the local `app` package
# ────────────────────────────────────────────────────────────
THIS_FILE = Path(__file__).resolve()
PROJECT_ROOT = THIS_FILE.parents[1]  # .../M3/milestone3

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# NOW import after sys.path is fixed
from app.neo4j_client import Neo4jClient
from app.retrieval_pipeline import run_retrieval
from app.llm_layer import generate_answer
from app.config import HF_TOKEN
from app.model_evaluator import ModelEvaluator  # ← MOVED HERE

# ────────────────────────────────────────────────────────────
# 2. Player Photo Helper (UI Avatars with Team Colors)
# ────────────────────────────────────────────────────────────
TEAM_COLORS = {
    "Arsenal": "EF0107",
    "Aston Villa": "95BFE5",
    "Bournemouth": "DA291C",
    "Brentford": "FBB800",
    "Brighton": "0057B8",
    "Chelsea": "034694",
    "Crystal Palace": "1B458F",
    "Everton": "003399",
    "Fulham": "000000",
    "Leeds": "FFCD00",
    "Leicester": "003090",
    "Liverpool": "C8102E",
    "Man City": "6CABDD",
    "Man Utd": "DA291C",
    "Newcastle": "241F20",
    "Nott'm Forest": "DD0000",
    "Southampton": "D71920",
    "Spurs": "132257",
    "West Ham": "7A263A",
    "Wolves": "FDB913",
}

POSITION_COLORS = {
    "GK": "FFC107",
    "DEF": "2196F3",
    "MID": "4CAF50",
    "FWD": "F44336",
}


def get_player_photo_url(player_name: str, team: str = None, position: str = None) -> str:
    """
    Generate player avatar using UI Avatars API with smart color assignment
    
    Args:
        player_name: Full player name
        team: Team name (optional, for team color)
        position: Position (optional, for position color)
    
    Returns:
        UI Avatars URL with customized colors
    """
    # Clean name for URL
    clean_name = player_name.strip()
    initials = ''.join([word[0].upper() for word in clean_name.split()[:2]])
    
    # Determine background color (priority: team > position > default)
    if team and team in TEAM_COLORS:
        bg_color = TEAM_COLORS[team]
    elif position and position in POSITION_COLORS:
        bg_color = POSITION_COLORS[position]
    else:
        # Generate consistent color from name hash
        name_hash = int(hashlib.md5(clean_name.encode()).hexdigest(), 16)
        colors = ["667eea", "764ba2", "f093fb", "4facfe", "43e97b", "fa709a"]
        bg_color = colors[name_hash % len(colors)]
    
    # Build UI Avatars URL
    params = {
        "name": clean_name.replace(" ", "+"),
        "background": bg_color,
        "color": "ffffff",
        "size": "250",
        "bold": "true",
        "font-size": "0.4",
        "rounded": "false",
        "uppercase": "true",
    }
    
    query_string = "&".join([f"{k}={v}" for k, v in params.items()])
    return f"https://ui-avatars.com/api/?{query_string}"


# ────────────────────────────────────────────────────────────
# 3. Streamlit page config
# ────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="FPL Intelligence Hub",
    page_icon="⚽",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ────────────────────────────────────────────────────────────
# Global styling
# ────────────────────────────────────────────────────────────
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Bebas+Neue&family=Rajdhani:wght@400;600;700&display=swap');

    :root {
        --fpl-purple: #37003c;
        --fpl-pink: #ff2882;
        --fpl-cyan: #00ff87;
        --fpl-dark: #1a1a2e;
        --fpl-card-bg: rgba(12, 12, 30, 0.95);
        --grass-green: #2ecc71;
        --pitch-dark: #0a4d2e;
    }

    .main {
        background: 
            repeating-linear-gradient(
                0deg,
                rgba(14, 77, 46, 0.1) 0px,
                rgba(14, 77, 46, 0.1) 40px,
                rgba(10, 60, 38, 0.15) 40px,
                rgba(10, 60, 38, 0.15) 80px
            ),
            radial-gradient(circle at top, #37003c 0%, #0b1020 40%, #050814 100%);
        position: relative;
    }

    @keyframes stadium-lights {
        0%, 100% { opacity: 0.3; }
        50% { opacity: 0.6; }
    }

    .main::before {
        content: '';
        position: fixed;
        top: 0;
        left: 0;
        right: 0;
        height: 200px;
        background: radial-gradient(ellipse at top, rgba(255, 255, 255, 0.1) 0%, transparent 70%);
        pointer-events: none;
        animation: stadium-lights 4s ease-in-out infinite;
        z-index: 0;
    }

    .fpl-header {
        background: 
            linear-gradient(135deg, rgba(55, 0, 60, 0.95), rgba(74, 14, 78, 0.95)),
            url("data:image/svg+xml,%3Csvg width='60' height='60' viewBox='0 0 60 60' xmlns='http://www.w3.org/2000/svg'%3E%3Cpath d='M30 0l5 15h16l-13 10 5 15-13-10-13 10 5-15-13-10h16z' fill='%2300ff87' fill-opacity='0.05'/%3E%3C/svg%3E");
        padding: 2rem 2.5rem;
        border-radius: 20px;
        margin-bottom: 2rem;
        box-shadow: 
            0 15px 40px rgba(0, 0, 0, 0.7),
            inset 0 1px 0 rgba(255, 255, 255, 0.1);
        border: 2px solid rgba(0, 255, 135, 0.3);
        position: relative;
        overflow: hidden;
    }

    .fpl-header::after {
        content: '⚽';
        position: absolute;
        right: 30px;
        top: 50%;
        transform: translateY(-50%);
        font-size: 8rem;
        opacity: 0.08;
        animation: rotate-ball 20s linear infinite;
    }

    @keyframes rotate-ball {
        from { transform: translateY(-50%) rotate(0deg); }
        to { transform: translateY(-50%) rotate(360deg); }
    }

    .main-title {
        font-family: 'Bebas Neue', sans-serif;
        font-size: 3.5rem;
        font-weight: 900;
        color: white;
        margin: 0;
        text-shadow: 
            0 0 20px rgba(0, 255, 135, 0.5),
            0 4px 12px rgba(0,0,0,0.8);
        letter-spacing: 2px;
        position: relative;
        z-index: 1;
    }

    .subtitle {
        font-family: 'Rajdhani', sans-serif;
        font-size: 1.15rem;
        color: var(--fpl-cyan);
        margin-top: 0.5rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 1px;
        position: relative;
        z-index: 1;
    }

    [data-testid="stSidebar"] {
        background: 
            linear-gradient(180deg, 
                var(--fpl-purple) 0%, 
                #2d0034 50%,
                #1a0020 100%
            );
        border-right: 2px solid rgba(0, 255, 135, 0.2);
    }

    [data-testid="stSidebar"]::before {
        content: '⚽ 🏆 ⚽';
        display: block;
        text-align: center;
        font-size: 1.5rem;
        padding: 1rem 0;
        opacity: 0.3;
    }

    [data-testid="stSidebar"] h2, 
    [data-testid="stSidebar"] h3 {
        font-family: 'Bebas Neue', sans-serif;
        color: var(--fpl-cyan);
        font-weight: 700;
        letter-spacing: 1px;
        text-shadow: 0 2px 8px rgba(0, 255, 135, 0.3);
    }

    [data-testid="stSidebar"] label {
        font-family: 'Rajdhani', sans-serif;
        color: white !important;
        font-weight: 600;
    }

    .stTextInput input {
        background: 
            linear-gradient(90deg, 
                rgba(255, 255, 255, 0.03) 0%,
                rgba(255, 255, 255, 0.08) 50%,
                rgba(255, 255, 255, 0.03) 100%
            );
        border: 2px solid rgba(0, 255, 135, 0.2);
        border-radius: 12px;
        color: white;
        font-size: 1.1rem;
        padding: 1rem 1.2rem;
        font-family: 'Rajdhani', sans-serif;
        font-weight: 600;
        transition: all 0.3s ease;
    }

    .stTextInput input:focus {
        border-color: var(--fpl-pink);
        box-shadow: 
            0 0 25px rgba(255, 40, 130, 0.4),
            0 0 50px rgba(0, 255, 135, 0.2);
        background: rgba(255, 255, 255, 0.1);
    }

    .stButton button {
        background: linear-gradient(135deg, var(--fpl-pink) 0%, #ff0066 100%);
        color: white;
        font-family: 'Bebas Neue', sans-serif;
        font-weight: 700;
        font-size: 1.3rem;
        letter-spacing: 1px;
        padding: 0.8rem 2rem;
        border: none;
        border-radius: 50px;
        box-shadow: 
            0 6px 20px rgba(255, 40, 130, 0.5),
            inset 0 1px 0 rgba(255, 255, 255, 0.2);
        transition: all 0.3s cubic-bezier(0.68, -0.55, 0.265, 1.55);
        position: relative;
        overflow: hidden;
    }

    .stButton button::before {
        content: '';
        position: absolute;
        top: 50%;
        left: 50%;
        width: 0;
        height: 0;
        background: rgba(255, 255, 255, 0.2);
        border-radius: 50%;
        transform: translate(-50%, -50%);
        transition: width 0.6s, height 0.6s;
    }

    .stButton button:hover::before {
        width: 300px;
        height: 300px;
    }

    .stButton button:hover {
        transform: translateY(-3px) scale(1.05);
        box-shadow: 
            0 10px 30px rgba(255, 40, 130, 0.8),
            0 0 40px rgba(0, 255, 135, 0.3);
    }

    .stTabs [data-baseweb="tab-list"] {
        gap: 10px;
        background: linear-gradient(135deg, rgba(55, 0, 60, 0.5), rgba(12, 12, 30, 0.8));
        padding: 1rem;
        border-radius: 15px;
        margin-bottom: 2rem;
    }
    
    .stTabs [data-baseweb="tab"] {
        height: 60px;
        background: rgba(0, 0, 0, 0.3);
        border-radius: 10px;
        padding: 0 2rem;
        font-family: 'Bebas Neue', sans-serif;
        font-size: 1.2rem;
        color: rgba(255, 255, 255, 0.7);
        border: 2px solid transparent;
        transition: all 0.3s ease;
    }
    
    .stTabs [data-baseweb="tab"]:hover {
        background: rgba(0, 255, 135, 0.1);
        border-color: var(--fpl-cyan);
        color: var(--fpl-cyan);
        transform: translateY(-2px);
    }
    
    .stTabs [aria-selected="true"] {
        background: linear-gradient(135deg, var(--fpl-cyan), var(--fpl-pink));
        color: white;
        border-color: var(--fpl-cyan);
        box-shadow: 0 5px 20px rgba(0, 255, 135, 0.4);
    }
    
    .stTabs [data-baseweb="tab-panel"] {
        padding-top: 2rem;
    }

    .player-card {
        background: rgba(0, 0, 0, 0.4);
        padding: 0;
        border-radius: 12px;
        margin: 0.5rem 0;
        transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
        cursor: pointer;
        position: relative;
        overflow: hidden;
        border: 2px solid rgba(0, 255, 135, 0.2);
    }
    
    .player-card::before {
        content: '';
        position: absolute;
        top: 0;
        left: 0;
        right: 0;
        bottom: 0;
        background: linear-gradient(135deg, transparent, rgba(0, 255, 135, 0.1));
        opacity: 0;
        transition: opacity 0.3s ease;
    }
    
    .player-card:hover {
        transform: translateY(-8px) scale(1.02);
        box-shadow: 0 15px 40px rgba(0, 255, 135, 0.4);
        background: rgba(0, 255, 135, 0.05);
        border-color: var(--fpl-cyan);
    }
    
    .player-card:hover::before {
        opacity: 1;
    }

    .player-photo-container {
        width: 100%;
        height: 200px;
        background: linear-gradient(135deg, rgba(55, 0, 60, 0.9), rgba(12, 12, 30, 0.9));
        display: flex;
        align-items: center;
        justify-content: center;
        overflow: hidden;
        position: relative;
    }

    .player-photo {
        width: 100%;
        height: 100%;
        object-fit: contain;
        transition: transform 0.3s ease;
        padding: 1rem;
    }

    .player-card:hover .player-photo {
        transform: scale(1.15);
    }

    .player-info-section {
        padding: 1.2rem;
        position: relative;
        z-index: 1;
    }
    
    .player-name {
        font-family: 'Bebas Neue', sans-serif;
        font-size: 1.4rem;
        color: white;
        margin-bottom: 0.5rem;
        transition: color 0.3s ease;
    }
    
    .player-card:hover .player-name {
        color: var(--fpl-cyan);
        text-shadow: 0 0 10px rgba(0, 255, 135, 0.5);
    }

    .player-card-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
        gap: 1.5rem;
        margin-top: 1rem;
    }

    .player-card[data-number]::after {
        content: attr(data-number);
        position: absolute;
        top: 10px;
        right: 10px;
        font-size: 3rem;
        font-family: 'Bebas Neue', sans-serif;
        font-weight: 900;
        color: rgba(255, 255, 255, 0.2);
        background: rgba(0, 0, 0, 0.5);
        padding: 0.2rem 0.8rem;
        border-radius: 50%;
        line-height: 1;
        pointer-events: none;
        z-index: 10;
    }

    .player-header {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        margin-bottom: 1rem;
    }

    .player-meta {
        font-family: 'Rajdhani', sans-serif;
        font-size: 0.85rem;
        text-transform: uppercase;
        letter-spacing: 0.1em;
        color: var(--fpl-cyan);
        font-weight: 600;
    }

    .badge {
        display: inline-block;
        padding: 0.25rem 0.7rem;
        border-radius: 20px;
        font-size: 0.75rem;
        font-family: 'Bebas Neue', sans-serif;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.5px;
        box-shadow: 0 2px 8px rgba(0, 0, 0, 0.3);
    }

    .badge-pos {
        background: linear-gradient(135deg, var(--fpl-pink), #ff0066);
        color: white;
        border: 1px solid rgba(255, 255, 255, 0.2);
    }

    .badge-team {
        background: linear-gradient(135deg, var(--fpl-cyan), #00cc70);
        color: var(--fpl-dark);
        border: 1px solid rgba(0, 0, 0, 0.1);
        font-weight: 900;
    }

    .stat-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin: 0.4rem 0;
        padding: 0.3rem 0;
        font-family: 'Rajdhani', sans-serif;
        font-size: 0.95rem;
        font-weight: 600;
        color: rgba(255,255,255,0.9);
        border-bottom: 1px solid rgba(255, 255, 255, 0.05);
    }

    .stat-label {
        opacity: 0.7;
        text-transform: uppercase;
        font-size: 0.8rem;
        letter-spacing: 0.5px;
    }

    .stat-label::before {
        content: '▸ ';
        color: var(--fpl-cyan);
    }

    .stat-value {
        font-family: 'Bebas Neue', sans-serif;
        font-size: 1.2rem;
        color: var(--fpl-cyan);
        text-shadow: 0 0 10px rgba(0, 255, 135, 0.3);
    }

    .stat-badge {
        display: inline-block;
        background: rgba(0, 255, 135, 0.1);
        padding: 0.3rem 0.8rem;
        border-radius: 20px;
        margin: 0.2rem;
        font-size: 0.85rem;
        border: 1px solid rgba(0, 255, 135, 0.3);
    }

    .score-bar-container {
        margin-top: 0.8rem;
        background: 
            repeating-linear-gradient(
                90deg,
                rgba(14, 77, 46, 0.3) 0px,
                rgba(14, 77, 46, 0.3) 10px,
                rgba(10, 60, 38, 0.3) 10px,
                rgba(10, 60, 38, 0.3) 20px
            );
        border-radius: 50px;
        overflow: hidden;
        height: 8px;
        position: relative;
        border: 1px solid rgba(0, 255, 135, 0.2);
    }

    .score-bar-fill {
        height: 100%;
        background: linear-gradient(90deg, 
            var(--fpl-pink) 0%, 
            var(--fpl-cyan) 100%
        );
        box-shadow: 0 0 15px rgba(0, 255, 135, 0.6);
        transition: width 1s ease;
    }

    .score-text {
        margin-top: 0.4rem;
        font-family: 'Rajdhani', sans-serif;
        font-size: 0.8rem;
        color: var(--fpl-cyan);
        text-align: right;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.5px;
    }

    .comparison-card {
        background: linear-gradient(135deg, rgba(55, 0, 60, 0.6), rgba(12, 12, 30, 0.8));
        padding: 2rem;
        border-radius: 20px;
        border: 2px solid var(--fpl-cyan);
        box-shadow: 0 10px 30px rgba(0, 255, 135, 0.2);
        transition: all 0.3s ease;
    }

    .comparison-card:hover {
        box-shadow: 0 15px 50px rgba(0, 255, 135, 0.4);
        transform: translateY(-5px);
    }

    .result-card {
        background: 
            linear-gradient(135deg, 
                rgba(55, 0, 60, 0.75), 
                rgba(5, 8, 20, 0.95)
            );
        border-left: 5px solid var(--fpl-cyan);
        padding: 1.8rem 2rem;
        border-radius: 16px;
        margin: 1rem 0 2rem 0;
        backdrop-filter: blur(15px);
        border: 2px solid rgba(0, 255, 135, 0.2);
        box-shadow: 
            0 12px 35px rgba(0,0,0,0.7),
            inset 0 1px 0 rgba(255, 255, 255, 0.05);
        position: relative;
    }

    .result-card::before {
        content: '🏆';
        position: absolute;
        top: 15px;
        right: 20px;
        font-size: 3rem;
        opacity: 0.1;
    }

    h2, h3, h4 {
        font-family: 'Bebas Neue', sans-serif !important;
        color: var(--fpl-cyan) !important;
        letter-spacing: 1px !important;
        text-shadow: 0 2px 8px rgba(0, 255, 135, 0.3) !important;
    }

    .streamlit-expanderHeader {
        font-family: 'Rajdhani', sans-serif;
        font-weight: 700;
        background: rgba(12, 12, 30, 0.5) !important;
        border: 1px solid rgba(0, 255, 135, 0.15) !important;
        border-radius: 8px !important;
    }

    .stSlider > div > div > div {
        background: linear-gradient(90deg, var(--fpl-purple), var(--pitch-dark));
    }

    .stSlider > div > div > div > div {
        background: linear-gradient(135deg, var(--fpl-pink), var(--fpl-cyan));
        box-shadow: 0 0 15px rgba(255, 40, 130, 0.5);
    }

    .stInfo {
        background: rgba(0, 255, 135, 0.1) !important;
        border-left: 4px solid var(--fpl-cyan) !important;
        border-radius: 8px !important;
    }

    .stWarning {
        background: rgba(255, 193, 7, 0.1) !important;
        border-left: 4px solid #ffc107 !important;
        border-radius: 8px !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ────────────────────────────────────────────────────────────
# Hero section
# ────────────────────────────────────────────────────────────
def render_hero_section() -> None:
    st.markdown(
        """
        <div class='fpl-header'>
            <div class='main-title'>⚽ FPL INTELLIGENCE HUB</div>
            <div class='subtitle'>AI-Powered Fantasy Premier League Analytics | 2021–2023 Seasons</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ────────────────────────────────────────────────────────────
# Player comparison + charts
# ────────────────────────────────────────────────────────────
def render_comparison_card(player: Dict[str, Any], side: str) -> None:
    name = player.get("name", "Unknown")
    team = player.get("team", "N/A")
    position = player.get("position", "N/A")
    total_points = player.get("total_points", 0)
    goals = player.get("goals", 0)
    assists = player.get("assists", 0)
    photo_url = get_player_photo_url(name, team, position)

    border_color = "#00ff87" if side == "left" else "#e90052"

    st.markdown(
        f"""
        <div class="comparison-card" style="border-color: {border_color};">
            <div style="text-align: center; margin-bottom: 1.5rem;">
                <img src="{photo_url}" 
                     style="width: 120px; height: 120px; border-radius: 50%; object-fit: cover; 
                            border: 4px solid {border_color}; margin-bottom: 1rem; box-shadow: 0 5px 20px rgba(0,0,0,0.5);">
                <h2 style="margin: 0; color: {border_color};">{name}</h2>
                <p style="color: rgba(255,255,255,0.7); margin-top: 0.5rem;">
                    {team} | {position}
                </p>
            </div>
            <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 1rem; margin-top: 1rem;">
                <div style="text-align: center; background: rgba(0,0,0,0.3); padding: 1rem; border-radius: 10px;">
                    <div style="font-size: 2rem; color: {border_color}; font-weight: bold;">{total_points}</div>
                    <div style="color: rgba(255,255,255,0.6); font-size: 0.85rem;">Points</div>
                </div>
                <div style="text-align: center; background: rgba(0,0,0,0.3); padding: 1rem; border-radius: 10px;">
                    <div style="font-size: 2rem; color: {border_color}; font-weight: bold;">{goals}</div>
                    <div style="color: rgba(255,255,255,0.6); font-size: 0.85rem;">Goals</div>
                </div>
                <div style="text-align: center; background: rgba(0,0,0,0.3); padding: 1rem; border-radius: 10px;">
                    <div style="font-size: 2rem; color: {border_color}; font-weight: bold;">{assists}</div>
                    <div style="color: rgba(255,255,255,0.6); font-size: 0.85rem;">Assists</div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_radar_comparison(player1: Dict[str, Any], player2: Dict[str, Any]) -> None:
    categories = ["Points", "Goals", "Assists"]

    p1_values = [
        player1.get("total_points", 0) / 10,
        player1.get("goals", 0) * 5,
        player1.get("assists", 0) * 5,
    ]
    p2_values = [
        player2.get("total_points", 0) / 10,
        player2.get("goals", 0) * 5,
        player2.get("assists", 0) * 5,
    ]

    fig = go.Figure()
    fig.add_trace(
        go.Scatterpolar(
            r=p1_values,
            theta=categories,
            fill="toself",
            name=player1.get("name", "Player 1"),
            line=dict(color="#00ff87", width=2),
        )
    )
    fig.add_trace(
        go.Scatterpolar(
            r=p2_values,
            theta=categories,
            fill="toself",
            name=player2.get("name", "Player 2"),
            line=dict(color="#e90052", width=2),
        )
    )

    fig.update_layout(
        polar=dict(
            radialaxis=dict(
                visible=True,
                range=[0, max(max(p1_values), max(p2_values)) * 1.2],
            ),
            bgcolor="rgba(0,0,0,0.3)",
        ),
        showlegend=True,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="white"),
        height=400,
    )
    st.plotly_chart(fig, use_container_width=True)


def render_bar_comparison(player1: Dict[str, Any], player2: Dict[str, Any]) -> None:
    stats = {
        "Total Points": [player1.get("total_points", 0), player2.get("total_points", 0)],
        "Goals": [player1.get("goals", 0), player2.get("goals", 0)],
        "Assists": [player1.get("assists", 0), player2.get("assists", 0)],
    }

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            name=player1.get("name", "Player 1"),
            x=list(stats.keys()),
            y=[stats[k][0] for k in stats.keys()],
            marker_color="#00ff87",
            text=[stats[k][0] for k in stats.keys()],
            textposition="auto",
        )
    )
    fig.add_trace(
        go.Bar(
            name=player2.get("name", "Player 2"),
            x=list(stats.keys()),
            y=[stats[k][1] for k in stats.keys()],
            marker_color="#e90052",
            text=[stats[k][1] for k in stats.keys()],
            textposition="auto",
        )
    )

    fig.update_layout(
        barmode="group",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="white"),
        height=400,
        xaxis=dict(gridcolor="rgba(255,255,255,0.1)"),
        yaxis=dict(gridcolor="rgba(255,255,255,0.1)"),
    )
    st.plotly_chart(fig, use_container_width=True)


def render_player_comparison(players: List[Dict[str, Any]]) -> None:
    if len(players) < 2:
        st.info("💡 Select at least 2 players to compare.")
        return

    st.markdown("### 📊 Player Comparison")

    player_names = [p.get("name", "Unknown") for p in players[:10]]

    col1, col2 = st.columns(2)
    with col1:
        player1_name = st.selectbox("👤 Player 1", player_names, key="cmp_p1")
    with col2:
        player2_name = st.selectbox(
            "👤 Player 2",
            player_names,
            index=1 if len(player_names) > 1 else 0,
            key="cmp_p2",
        )

    player1 = next((p for p in players if p.get("name") == player1_name), None)
    player2 = next((p for p in players if p.get("name") == player2_name), None)
    if not player1 or not player2:
        return

    col1, col2 = st.columns(2)
    with col1:
        render_comparison_card(player1, "left")
    with col2:
        render_comparison_card(player2, "right")

    st.markdown("#### 📈 Performance Radar")
    render_radar_comparison(player1, player2)

    st.markdown("#### 📊 Stats Breakdown")
    render_bar_comparison(player1, player2)


# ────────────────────────────────────────────────────────────
# Squad charts + squad builder
# ────────────────────────────────────────────────────────────
def render_squad_charts(results: List[Dict[str, Any]]) -> None:
    all_players: List[Dict[str, Any]] = []
    for pos_data in results:
        all_players.extend(pos_data.get("top_players", []))
    if not all_players:
        return

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("#### 📊 Position Distribution")
        position_counts: Dict[str, int] = {}
        for pos_data in results:
            pos = pos_data.get("position", "Unknown")
            count = len(pos_data.get("top_players", []))
            position_counts[pos] = count

        fig = go.Figure(
            data=[
                go.Pie(
                    labels=list(position_counts.keys()),
                    values=list(position_counts.values()),
                    hole=0.4,
                    marker=dict(
                        colors=["#FFC107", "#2196F3", "#4CAF50", "#F44336"]
                    ),
                    textfont=dict(size=16, color="white"),
                )
            ]
        )
        fig.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font=dict(color="white"),
            height=300,
            showlegend=True,
        )
        st.plotly_chart(fig, use_container_width=True)

    with col2:
        st.markdown("#### 💰 Budget Allocation")
        position_costs: Dict[str, float] = {}
        for pos_data in results:
            pos = pos_data.get("position", "Unknown")
            cost = sum(
                p.get("price", 0) for p in pos_data.get("top_players", [])
            )
            position_costs[pos] = cost

        fig = go.Figure(
            data=[
                go.Bar(
                    x=list(position_costs.keys()),
                    y=list(position_costs.values()),
                    marker=dict(
                        color=list(position_costs.values()),
                        colorscale="Viridis",
                        showscale=False,
                    ),
                    text=[f"£{v:.1f}m" for v in position_costs.values()],
                    textposition="auto",
                )
            ]
        )
        fig.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font=dict(color="white"),
            height=300,
            xaxis=dict(gridcolor="rgba(255,255,255,0.1)"),
            yaxis=dict(
                gridcolor="rgba(255,255,255,0.1)", title="Cost (£m)"
            ),
        )
        st.plotly_chart(fig, use_container_width=True)

    st.markdown("#### ⭐ Top 5 Point Scorers in Squad")
    sorted_players = sorted(
        all_players, key=lambda x: x.get("total_points", 0), reverse=True
    )[:5]

    fig = go.Figure(
        data=[
            go.Bar(
                y=[p.get("player", "Unknown") for p in sorted_players],
                x=[p.get("total_points", 0) for p in sorted_players],
                orientation="h",
                marker=dict(
                    color=[p.get("total_points", 0) for p in sorted_players],
                    colorscale="Plasma",
                    showscale=False,
                ),
                text=[p.get("total_points", 0) for p in sorted_players],
                textposition="auto",
            )
        ]
    )
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="white"),
        height=300,
        xaxis=dict(
            gridcolor="rgba(255,255,255,0.1)", title="Total Points"
        ),
        yaxis=dict(gridcolor="rgba(255,255,255,0.1)"),
    )
    st.plotly_chart(fig, use_container_width=True)


def render_player_cards(players: List[Dict[str, Any]]) -> None:
    if not players:
        st.info("No players found for this query.")
        return

    st.markdown("#### 🎯 Top Recommended Players")
    st.markdown("<div class='player-card-grid'>", unsafe_allow_html=True)

    for idx, p in enumerate(players, 1):
        name = p.get("name", "Unknown")
        team = p.get("team", "Unknown")
        pos = p.get("position", "?")
        goals = p.get("goals", 0)
        assists = p.get("assists", 0)
        pts = p.get("total_points", 0)
        score = p.get("score") or 0.0
        score_pct = max(0.0, min(float(score) * 100.0, 100.0))
        
        photo_url = get_player_photo_url(name, team, pos)

        card_html = f"""
        <div class="player-card" data-number="{idx}">
            <div class="player-photo-container">
                <img src="{photo_url}" 
                     class="player-photo"
                     alt="{name}">
            </div>
            <div class="player-info-section">
                <div class="player-header">
                    <div>
                        <div class="player-name">{name}</div>
                        <div class="player-meta">{team}</div>
                    </div>
                    <div style="text-align: right;">
                        <div><span class="badge badge-pos">{pos}</span></div>
                        <div style="margin-top: 0.3rem;"><span class="badge badge-team">{team}</span></div>
                    </div>
                </div>
                <div class="stat-row"><span class="stat-label">Goals</span><span class="stat-value">{goals}</span></div>
                <div class="stat-row"><span class="stat-label">Assists</span><span class="stat-value">{assists}</span></div>
                <div class="stat-row"><span class="stat-label">Total Points</span><span class="stat-value">{pts}</span></div>
                <div class="score-bar-container"><div class="score-bar-fill" style="width:{score_pct:.1f}%"></div></div>
                <div class="score-text">⚡ Match Score: {score:.3f}</div>
            </div>
        </div>
        """
        st.markdown(card_html, unsafe_allow_html=True)

    st.markdown("</div>", unsafe_allow_html=True)


def render_captain_picks(results: List[Dict[str, Any]]) -> None:
    if not results:
        st.info("No captain recommendations found.")
        return

    st.markdown("#### 👑 Captain Recommendations")

    for idx, player in enumerate(results[:5], 1):
        name = player.get("player", "Unknown")
        pos = player.get("position", "?")
        pts = player.get("total_points", 0)
        goals = player.get("goals", 0)
        assists = player.get("assists", 0)

        icon = "👑" if idx == 1 else "⭐" if idx == 2 else "🎯"

        st.markdown(
            f"""
            <div class="result-card" style="margin-bottom: 1rem;">
                <h4 style="color: var(--fpl-cyan); margin: 0;">
                    {icon} #{idx} - {name}
                </h4>
                <p style="margin: 0.5rem 0; color: rgba(255,255,255,0.8);">
                    <strong>Position:</strong> {pos} | 
                    <strong>Points:</strong> {pts} | 
                    <strong>Goals:</strong> {goals} | 
                    <strong>Assists:</strong> {assists}
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_squad_builder(results: List[Dict[str, Any]]) -> None:
    if not results:
        st.info("No squad data found.")
        return

    st.markdown("### 🏆 Optimized 15-Player Squad (100M Budget)")

    render_squad_charts(results)

    st.markdown("---")
    st.markdown("### 👥 Squad Members")

    total_cost = 0.0
    total_points = 0.0
    squad_by_position: Dict[str, List[Dict[str, Any]]] = {}

    for position_data in results:
        position = position_data.get("position", "?")
        players = position_data.get("top_players", [])
        if players:
            squad_by_position[position] = players

    position_order = ["GK", "DEF", "MID", "FWD"]
    position_colors = {
        "GK": "#FFC107",
        "DEF": "#2196F3",
        "MID": "#4CAF50",
        "FWD": "#F44336",
    }
    position_icons = {
        "GK": "🧤",
        "DEF": "🛡️",
        "MID": "⚡",
        "FWD": "⚽",
    }

    for position in position_order:
        if position not in squad_by_position:
            continue

        players = squad_by_position[position]
        color = position_colors.get(position, "#00ff87")
        icon = position_icons.get(position, "⚽")

        st.markdown(
            f"""
            <div style="background: linear-gradient(135deg, rgba(55, 0, 60, 0.5), rgba(12, 12, 30, 0.8)); 
                 border-left: 5px solid {color}; padding: 1rem; border-radius: 12px; margin: 1rem 0;">
                <h4 style="color: {color}; margin: 0 0 0.5rem 0; font-family: 'Bebas Neue', sans-serif;">
                    {icon} {position} ({len(players)} Players)
                </h4>
            </div>
            """,
            unsafe_allow_html=True,
        )

        cols = st.columns(min(len(players), 3))
        for idx, player in enumerate(players):
            name = player.get("player", "Unknown")
            pts = float(player.get("total_points", 0))
            price = float(player.get("price", 0))
            value_ratio = float(player.get("value_ratio", 0) or 0)
            goals = player.get("goals", 0)
            assists = player.get("assists", 0)

            total_cost += price
            total_points += pts

            if value_ratio > 0:
                actual_value = value_ratio
            else:
                actual_value = pts / price if price > 0 else 0

            photo_url = get_player_photo_url(name, None, position)

            with cols[idx % 3]:
                st.markdown(
                    f"""
                    <div class="player-card" style="border: 2px solid {color};">
                        <div style="width: 100%; height: 120px; background: linear-gradient(135deg, rgba(55, 0, 60, 0.5), rgba(12, 12, 30, 0.8)); 
                             display: flex; align-items: center; justify-content: center; overflow: hidden; border-radius: 10px 10px 0 0;">
                            <img src="{photo_url}" 
                                 style="width: 100%; height: 100%; object-fit: contain; padding: 0.5rem;">
                        </div>
                        <div style="padding: 1rem;">
                            <div class="player-name">{name}</div>
                            <div style="color: rgba(255,255,255,0.7); font-size: 0.9rem; margin: 0.3rem 0;">
                                💰 <strong>£{price:.1f}m</strong>
                            </div>
                            <div style="color: rgba(255,255,255,0.7); font-size: 0.9rem; margin: 0.3rem 0;">
                                📊 <strong>{int(pts)} pts</strong> | G: {goals} | A: {assists}
                            </div>
                            <div style="margin-top: 0.8rem;">
                                <span class="stat-badge" style="color: {color};">
                                    ⚡ {actual_value:.2f} pts/£
                                </span>
                            </div>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    budget_remaining = 100 - total_cost
    budget_color = "#4CAF50" if budget_remaining >= 0 else "#F44336"

    st.markdown("---")
    st.markdown(
        f"""
        <div style="background: linear-gradient(135deg, rgba(55, 0, 60, 0.9), rgba(12, 12, 30, 0.95)); 
             padding: 2rem; border-radius: 16px; border: 2px solid var(--fpl-cyan);
             box-shadow: 0 10px 30px rgba(0, 255, 135, 0.2);">
            <h3 style="color: var(--fpl-cyan); margin-top: 0; font-family: 'Bebas Neue', sans-serif;">
                📊 Squad Summary
            </h3>
            <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 1rem; margin-top: 1rem;">
                <div style="text-align: center; padding: 1rem; background: rgba(0,0,0,0.3); border-radius: 8px;">
                    <div style="font-size: 0.9rem; color: rgba(255,255,255,0.6); margin-bottom: 0.5rem;">Total Cost</div>
                    <div style="font-size: 2rem; color: var(--fpl-pink); font-family: 'Bebas Neue', sans-serif;">
                        £{total_cost:.1f}m
                    </div>
                </div>
                <div style="text-align: center; padding: 1rem; background: rgba(0,0,0,0.3); border-radius: 8px;">
                    <div style="font-size: 0.9rem; color: rgba(255,255,255,0.6); margin-bottom: 0.5rem;">Budget Remaining</div>
                    <div style="font-size: 2rem; color: {budget_color}; font-family: 'Bebas Neue', sans-serif;">
                        £{budget_remaining:.1f}m
                    </div>
                </div>
                <div style="text-align: center; padding: 1rem; background: rgba(0,0,0,0.3); border-radius: 8px;">
                    <div style="font-size: 0.9rem; color: rgba(255,255,255,0.6); margin-bottom: 0.5rem;">Total Points</div>
                    <div style="font-size: 2rem; color: var(--fpl-cyan); font-family: 'Bebas Neue', sans-serif;">
                        {int(total_points)}
                    </div>
                </div>
                <div style="text-align: center; padding: 1rem; background: rgba(0,0,0,0.3); border-radius: 8px;">
                    <div style="font-size: 0.9rem; color: rgba(255,255,255,0.6); margin-bottom: 0.5rem;">Squad Size</div>
                    <div style="font-size: 2rem; color: white; font-family: 'Bebas Neue', sans-serif;">
                        {sum(len(squad_by_position.get(pos, [])) for pos in position_order)} / 15
                    </div>
                </div>
            </div>
            <div style="margin-top: 1.5rem; padding: 1rem; background: rgba(0, 255, 135, 0.1); 
                 border-radius: 8px; border-left: 4px solid var(--fpl-cyan);">
                <strong>💡 Formation:</strong> 
                {len(squad_by_position.get('GK', []))} GK - 
                {len(squad_by_position.get('DEF', []))} DEF - 
                {len(squad_by_position.get('MID', []))} MID - 
                {len(squad_by_position.get('FWD', []))} FWD
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ────────────────────────────────────────────────────────────
# Model Comparison Tab
# ────────────────────────────────────────────────────────────
def render_model_comparison_tab():
    """Tab for running model evaluation"""
    
    st.markdown("## 🔬 Model Comparison Evaluation")
    
    st.info("""
    This feature tests all 3 LLM models on the same set of queries
    to compare their performance on response time, accuracy, and quality.
    """)
    
    if st.button("🚀 Run Full Evaluation", type="primary"):
        with st.spinner("Running evaluation... This may take 5-10 minutes"):
            
            evaluator = ModelEvaluator()
            client = Neo4jClient()
            
            # Progress bar
            progress_bar = st.progress(0)
            status_text = st.empty()
            
            # Run evaluation
            results = evaluator.evaluate_all_models(client)
            progress_bar.progress(80)
            
            # Calculate metrics
            metrics = evaluator.calculate_metrics(results)
            progress_bar.progress(90)
            
            # Save report
            json_file, md_file = evaluator.save_results(results, metrics)
            progress_bar.progress(100)
            
            st.success(f"✅ Evaluation complete! Report saved to: {md_file}")
            
            # Display summary
            st.markdown("### 📊 Summary Results")
            
            # Create comparison dataframe
            import pandas as pd
            
            comparison_data = []
            for model, model_metrics in metrics.items():
                model_name = model.split("/")[-1]
                comparison_data.append({
                    "Model": model_name,
                    "Success Rate": f"{model_metrics['success_rate']:.1f}%",
                    "Avg Response Time": f"{model_metrics['avg_response_time']:.2f}s",
                    "Avg Tokens": f"{model_metrics['avg_tokens']:.0f}",
                    "Min/Max Time": f"{model_metrics['min_response_time']:.2f}s / {model_metrics['max_response_time']:.2f}s"
                })
            
            df = pd.DataFrame(comparison_data)
            st.dataframe(df, use_container_width=True)
            
            # Bar chart comparison
            fig = go.Figure()
            
            model_names = [m.split("/")[-1] for m in metrics.keys()]
            response_times = [metrics[m]['avg_response_time'] for m in metrics.keys()]
            
            fig.add_trace(go.Bar(
                x=model_names,
                y=response_times,
                text=[f"{t:.2f}s" for t in response_times],
                textposition='auto',
                marker_color=['#00ff87', '#ff2882', '#667eea']
            ))
            
            fig.update_layout(
                title="Average Response Time Comparison",
                xaxis_title="Model",
                yaxis_title="Time (seconds)",
                height=400,
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color="white"),
            )
            
            st.plotly_chart(fig, use_container_width=True)
            
            client.close()




# ────────────────────────────────────────────────────────────
# MAIN APP LOGIC
# ────────────────────────────────────────────────────────────
render_hero_section()

st.sidebar.markdown("## ⚙️ Settings")

retrieval_mode = st.sidebar.selectbox(
    "🔍 Retrieval Strategy",
    ["baseline", "embedding", "hybrid"],
    index=2,
    help="Choose how to search the knowledge graph",
)

embedding_model = st.sidebar.selectbox(
    "📚 Select Embedding Model", 
    ["MiniLM Model (main)", "MPNet Model (alt)"],  # Descriptive names
    help="Select embedding model for semantic search",
)

# Map descriptive names to internal model identifiers
embedding_model_mapping = {
    "MiniLM Model (main)": "main",
    "MPNet Model (alt)": "alt"
}


# Get the corresponding model identifier
embedding_model_selected = embedding_model_mapping.get(embedding_model, "main")  # Default to 'main'


llm_model = st.sidebar.selectbox(
    "🤖 LLM Model",
    [
        "meta-llama/Llama-3.2-1B-Instruct",
        "meta-llama/Llama-3.2-3B-Instruct",
        "HuggingFaceH4/zephyr-7b-beta",
    ],
    index=0,
    help="Select the AI model for generating answers",
)

max_new_tokens = st.sidebar.slider(
    "📝 Max Response Tokens",
    min_value=64,
    max_value=512,
    value=256,
    step=32,
    help="Maximum length of generated response",
)

temperature = st.sidebar.slider(
    "🌡️ Temperature",
    min_value=0.0,
    max_value=1.0,
    value=0.25,
    step=0.05,
    help="Higher = more creative, Lower = more focused",
)

st.sidebar.markdown("---")
st.sidebar.markdown("### 📊 About")
st.sidebar.info(
    """
    **Graph-RAG System**

    🔹 Neo4j Knowledge Graph  
    🔹 Semantic Embeddings  
    🔹 Hybrid Retrieval  
    🔹 LLM Answer Generation
    """
)

if not HF_TOKEN:
    st.sidebar.warning("⚠️ HF_TOKEN not set – LLM may fail")

st.sidebar.markdown("---")
st.sidebar.caption("🎯 Built for FPL Analytics | Milestone 3")

st.markdown("### 💬 Ask Your Question")

with st.expander("💡 Example Questions", expanded=False):
    col1, col2 = st.columns(2)
    with col1:
        st.markdown(
            """
        **🎯 Player Recommendations:**
        - Best midfielders in 2022 by total points  
        - Top goalkeepers with most saves in 2021-22  
        - Strong Arsenal midfielder who scores and assists  

        **⚡ Captain Picks:**
        - Best captain for gameweek 10 in 2022-23
        - Who to captain for gameweek 15?
        """
        )
    with col2:
        st.markdown(
            """
        **📊 Player Stats:**
        - How many goals did Haaland score in 2022/23?  
        - Chelsea attacking fullback with most assists  

        **🏆 Squad Builder:**
        - Build me the best squad with 100m budget for 2022-23
        """
        )

query = st.text_input(
    "Enter your question:",
    value="",
    placeholder="Example: Build me the best squad with 100m budget for 2022-23",
    label_visibility="collapsed",
)

# 🔹 Keep track of whether user has run the main answer once
if "run_answer" not in st.session_state:
    st.session_state.run_answer = False

col_run, _ = st.columns([1, 5])
run_clicked = col_run.button(
    "🚀 Generate Answer", type="primary", use_container_width=True
)

# If user clicked it in this run, flip the flag on
if run_clicked:
    st.session_state.run_answer = True


if st.session_state.run_answer and query.strip():
    client = Neo4jClient()
    with st.spinner("🔍 Searching knowledge graph..."):
        retrieval_result: Dict[str, Any] = run_retrieval(
         query, retrieval_mode, client, embedding_model=embedding_model_selected  # Pass embedding model
        )


    if retrieval_mode == "baseline":
        baseline_ctx = retrieval_result
        embed_ctx = None
        embedding_players: List[Dict[str, Any]] = []
    elif retrieval_mode == "embedding":
        baseline_ctx = None
        embed_ctx = retrieval_result
        embedding_players = retrieval_result.get("players", [])
    else:  # hybrid
        baseline_ctx = retrieval_result.get("baseline")
        embed_ctx = retrieval_result.get("embedding")
        embedding_players = (embed_ctx or {}).get("players", [])

    st.markdown("---")
    st.markdown("## 🧠 AI-Generated Insight")

    tabs = st.tabs(
    ["✨ Answer", "🎯 Player Recommendations", "🏆 Squad Builder", "📊 Raw Retrieval", "🔬 Model Comparison"]
    )

    # Tab 1: Answer
    with tabs[0]:
        try:
            if not HF_TOKEN:
                st.warning("⚠️ HF_TOKEN is not set – cannot call LLM.")
            else:
                with st.spinner("🤖 AI is thinking..."):
                    answer_text = generate_answer(
                        question=query,
                        baseline=baseline_ctx,
                        embedding=embed_ctx,
                        model_name=llm_model,
                        max_new_tokens=max_new_tokens,
                        temperature=temperature,
                    )
                st.markdown(
                    f"""
                    <div class='result-card'>
                        <h3 style='margin-top: 0;'>✨ Answer</h3>
                        {answer_text}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        except Exception as e:
            st.error(f"❌ LLM call failed: {e}")

    # Tab 2: Player Recommendations
    with tabs[1]:
        from app.intents import classify_intent

        intent = classify_intent(query)
        if intent.value == "captain_query" and baseline_ctx:
            render_captain_picks(baseline_ctx.get("results", []))
        elif retrieval_mode in ("embedding", "hybrid") and embedding_players:
            render_player_comparison(embedding_players)
            st.markdown("---")
            st.markdown("### 📋 All Results")
            render_player_cards(embedding_players)
            with st.expander("🔍 See raw player JSON"):
                st.json(embedding_players)
        elif retrieval_mode == "hybrid" and hybrid_players:
             st.markdown("### 🔀 Hybrid Ranked Players (Stats + Semantics)")
             render_player_comparison(hybrid_players)
             st.markdown("---")
             render_player_cards(hybrid_players)
        else:
            st.info(
                "ℹ️ No semantic player recommendations. Try player-focused queries!"
            )

    # Tab 3: Squad Builder
    with tabs[2]:
        from app.intents import classify_intent

        intent = classify_intent(query)
        if intent.value == "squad_builder":
            results = None
            if retrieval_mode == "hybrid" and isinstance(
                retrieval_result, dict
            ):
                baseline_data = retrieval_result.get("baseline")
                if baseline_data and "results" in baseline_data:
                    results = baseline_data["results"]
            elif retrieval_mode == "baseline":
                if baseline_ctx and "results" in baseline_ctx:
                    results = baseline_ctx["results"]

            if results and isinstance(results, list):
                first_item = results[0]
                if isinstance(first_item, dict) and "position" in first_item and "top_players" in first_item:
                    render_squad_builder(results)
                else:
                    st.error("❌ Unexpected data structure for squad builder.")
                    st.json(results[:3])
            else:
                st.warning(
                    "⚠️ No squad data found. Try: 'Build me the best squad with 100m budget for 2022-23'."
                )
        else:
            st.info("💡 Ask a squad-building question to use this tab.")

    # Tab 4: Raw Retrieval
    with tabs[3]:
        st.markdown("### 📊 Retrieval Debug View")
        
        if retrieval_mode in ("baseline", "hybrid") and baseline_ctx:
            with st.expander("🔍 Cypher Query", expanded=False):
                st.code(baseline_ctx["cypher"], language="cypher")
            with st.expander("📄 Baseline Results", expanded=True):
                st.json(baseline_ctx["results"])

        if retrieval_mode in ("embedding", "hybrid") and embed_ctx:
            with st.expander("🎯 Embedding Results (JSON)", expanded=False):
                st.json(embed_ctx)

    # Tab 5: Model Comparison (NEW)
    with tabs[4]:
        render_model_comparison_tab()

    client.close()

elif run_clicked and not query.strip():
    st.warning("⚠️ Please enter a question first!")
else:
    st.info(
        "👆 Enter your FPL question above and click **Generate Answer** to get AI-powered insights!"
    )


