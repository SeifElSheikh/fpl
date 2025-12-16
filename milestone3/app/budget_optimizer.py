"""
Smart budget optimizer: Pick best players first, fill gaps with budget options
"""

from typing import List, Dict, Any


def optimize_squad_budget(
    all_players: List[Dict[str, Any]], 
    budget: float = 100.0
) -> Dict[str, List[Dict[str, Any]]]:
    """
    SMART STRATEGY:
    1. Pick 1-2 premium players per position (best value ratio)
    2. Fill remaining slots with budget-friendly options
    3. Ensure exactly 15 players within £100m
    """
    
    print(f"\n{'='*70}")
    print(f"[OPTIMIZER] Starting with {len(all_players)} players, Budget: £{budget}m")
    print(f"{'='*70}")
    
    # Group players by position
    players_by_position = {
        "GK": [],
        "DEF": [],
        "MID": [],
        "FWD": []
    }
    
    for player in all_players:
        pos = player.get("position")
        if pos in players_by_position:
            players_by_position[pos].append(player)
    
    # Sort by value_ratio (best value first) for each position
    for pos in players_by_position:
        players_by_position[pos].sort(
            key=lambda x: x.get("value_ratio", 0), 
            reverse=True  # Highest value first
        )
    
    print(f"\n[AVAILABLE PLAYERS]")
    for pos, plist in players_by_position.items():
        print(f"  {pos}: {len(plist)} players")
        if plist:
            top = plist[0]
            print(f"    Best: {top.get('player')} (£{top.get('price')}m, {top.get('value_ratio', 0):.2f} pts/£)")
    
    # Squad requirements
    requirements = {
        "GK": 2,    # Pick 1 premium + 1 budget
        "DEF": 5,   # Pick 2 premium + 3 budget
        "MID": 5,   # Pick 2 premium + 3 budget
        "FWD": 3    # Pick 2 premium + 1 budget
    }
    
    # Premium allocation (how many top-value players per position)
    premium_picks = {
        "GK": 1,   # 1 premium GK
        "DEF": 2,  # 2 premium DEF
        "MID": 2,  # 2 premium MID
        "FWD": 2   # 2 premium FWD
    }
    
    selected_squad = {
        "GK": [],
        "DEF": [],
        "MID": [],
        "FWD": []
    }
    
    remaining_budget = budget
    
    # ==========================================
    # PHASE 1: Pick PREMIUM players (best value)
    # ==========================================
    print(f"\n{'='*70}")
    print(f"[PHASE 1] Selecting PREMIUM players (best value ratio)...")
    print(f"{'='*70}")
    
    for position in ["FWD", "MID", "DEF", "GK"]:  # Start with forwards (most expensive)
        premium_count = premium_picks[position]
        available = players_by_position[position]
        
        print(f"\n[{position}] Selecting {premium_count} premium player(s)...")
        
        for i, player in enumerate(available):
            if len(selected_squad[position]) >= premium_count:
                break
            
            player_price = player.get("price", 0)
            player_value = player.get("value_ratio", 0)
            
            # Reserve budget for remaining positions
            positions_left = 15 - sum(len(selected_squad[p]) for p in selected_squad)
            min_budget_needed = positions_left * 4.0  # Assume £4m minimum per player
            
            if player_price <= (remaining_budget - min_budget_needed):
                selected_squad[position].append(player)
                remaining_budget -= player_price
                print(f"  ✅ PREMIUM #{i+1}: {player.get('player')} - £{player_price}m ({player_value:.2f} pts/£)")
                print(f"     Budget left: £{remaining_budget:.1f}m")
            else:
                print(f"  ⚠️ Skipping {player.get('player')} (£{player_price}m) - would exceed budget")
    
    # ==========================================
    # PHASE 2: Fill BUDGET slots
    # ==========================================
    print(f"\n{'='*70}")
    print(f"[PHASE 2] Filling remaining slots with BUDGET players...")
    print(f"{'='*70}")
    
    # Sort by price (cheapest first) for budget picks
    for pos in players_by_position:
        players_by_position[pos].sort(key=lambda x: x.get("price", 999))
    
    for position in ["GK", "DEF", "MID", "FWD"]:
        required_count = requirements[position]
        current_count = len(selected_squad[position])
        needed = required_count - current_count
        
        if needed <= 0:
            continue
        
        print(f"\n[{position}] Need {needed} more budget player(s)...")
        
        for player in players_by_position[position]:
            if len(selected_squad[position]) >= required_count:
                break
            
            # Skip already selected
            if player in selected_squad[position]:
                continue
            
            player_price = player.get("price", 0)
            
            if player_price <= remaining_budget:
                selected_squad[position].append(player)
                remaining_budget -= player_price
                print(f"  ✅ BUDGET: {player.get('player')} - £{player_price}m")
            else:
                print(f"  ❌ Can't afford {player.get('player')} (£{player_price}m)")
    
    # ==========================================
    # FINAL SUMMARY
    # ==========================================
    total_selected = sum(len(selected_squad[pos]) for pos in selected_squad)
    total_cost = budget - remaining_budget
    total_points = sum(
        p.get("total_points", 0) 
        for pos in selected_squad 
        for p in selected_squad[pos]
    )
    
    print(f"\n{'='*70}")
    print(f"[FINAL SQUAD]")
    print(f"{'='*70}")
    print(f"  Players: {total_selected}/15")
    print(f"  Cost: £{total_cost:.1f}m / £{budget}m")
    print(f"  Remaining: £{remaining_budget:.1f}m")
    print(f"  Total Points: {total_points}")
    print(f"\n  Formation Breakdown:")
    
    for pos in ["GK", "DEF", "MID", "FWD"]:
        count = len(selected_squad[pos])
        req = requirements[pos]
        status = "✅" if count == req else "❌"
        print(f"    {status} {pos}: {count}/{req}")
    
    print(f"{'='*70}\n")
    
    return selected_squad


def format_squad_for_render(squad: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """
    Convert squad dict to UI format
    """
    result = []
    
    for position in ["GK", "DEF", "MID", "FWD"]:
        if position in squad and squad[position]:
            result.append({
                "position": position,
                "top_players": squad[position]
            })
    
    print(f"[FORMAT] Prepared {len(result)} position groups for rendering")
    return result