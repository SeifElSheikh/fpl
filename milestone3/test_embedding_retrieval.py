# milestone3/test_embedding_retrieval.py

from app.embedding_retrieval import semantic_player_search

def run_query(user_query: str, top_k: int = 5) -> None:
    print("=" * 80)
    print(f"USER QUERY: {user_query}")

    for mode in ("main", "alt", "both"):
        print(f"\n--- EMBEDDING MODEL MODE: {mode} ---")
        results = semantic_player_search(user_query, top_k=top_k, embedding_model=mode)

        for r in results:
            print(
                f"  - {r.name} ({r.position}, {r.team}) "
                f"score={r.score:.3f} | main={r.score_main:.3f} | alt={r.score_alt:.3f}"
            )
    print("-" * 80)




def main() -> None:
    run_query("strong Arsenal midfielder who scores and assists", top_k=5)
    run_query("best Man City striker for goals", top_k=5)
    run_query("creative Liverpool winger", top_k=5)
    run_query("Chelsea attacking fullback", top_k=5)


if __name__ == "__main__":
    main()
