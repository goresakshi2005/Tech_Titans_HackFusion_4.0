"""Would keyword search improve the "similar past cases" search? (feature #22, docs/DECISIONS.md #141)

For every past case, find its five most similar other cases and count how many share its category.
Two ways are compared on the same data: the vector search used today, and that search fused with a keyword
search by reciprocal-rank fusion. No AI call, nothing is written. Run from apps/api with the database up:
`python ../../scripts/measure_hybrid.py`. The plan keeps hybrid search only if it does better."""
import sys
from pathlib import Path

API = Path(__file__).resolve().parents[1] / "apps" / "api"
sys.path.insert(0, str(API))
from sqlalchemy import text  # noqa: E402

from app.db.session import SessionLocal  # noqa: E402

K, POOL, RRF = 5, 50, 60  # neighbours counted; candidates taken from each search; the usual fusion constant

VECTOR = text("""
    SELECT h.grievance_id, h.category_id FROM history h, (SELECT embedding FROM history WHERE grievance_id = :id) q
    WHERE h.grievance_id <> :id AND h.embedding IS NOT NULL
    ORDER BY h.embedding <=> q.embedding, h.grievance_id LIMIT :n""")
# Any shared word counts (an OR query): asking for every word of one complaint in another finds almost nothing.
KEYWORD = text("""
    WITH q AS (SELECT to_tsquery('english', (SELECT string_agg(word, ' | ') FROM unnest(tsvector_to_array(to_tsvector('english', complaint_text))) AS word
                                             WHERE word ~ '^[[:alnum:]]+$')) AS query
               FROM history WHERE grievance_id = :id)
    SELECT h.grievance_id, h.category_id FROM history h, q
    WHERE h.grievance_id <> :id AND to_tsvector('english', h.complaint_text) @@ q.query
    ORDER BY ts_rank_cd(to_tsvector('english', h.complaint_text), q.query) DESC, h.grievance_id LIMIT :n""")


def fuse(*rankings: list) -> list:
    score: dict = {}
    for ranking in rankings:
        for rank, row in enumerate(ranking, start=1):
            score[row] = score.get(row, 0.0) + 1.0 / (RRF + rank)
    return sorted(score, key=lambda row: (-score[row], row[0]))


def main() -> None:
    with SessionLocal() as db:
        cases = db.execute(text("SELECT grievance_id, category_id FROM history WHERE embedding IS NOT NULL ORDER BY grievance_id")).all()
        if not cases:
            raise SystemExit("no past cases with embeddings: start the API once so the history is embedded")
        totals = {"vector": [0, 0, 0], "keyword": [0, 0, 0], "hybrid": [0, 0, 0]}  # same-category neighbours, neighbours, cases all five right
        differ = 0
        for case_id, truth in cases:
            vector = [tuple(r) for r in db.execute(VECTOR, {"id": case_id, "n": POOL})]
            keyword = [tuple(r) for r in db.execute(KEYWORD, {"id": case_id, "n": POOL})]
            found = {"vector": vector[:K], "keyword": keyword[:K], "hybrid": fuse(vector, keyword)[:K]}
            differ += {r[0] for r in found["vector"]} != {r[0] for r in found["hybrid"]}
            for name, rows in found.items():
                same = sum(category == truth for _, category in rows)
                totals[name][0] += same
                totals[name][1] += len(rows)
                totals[name][2] += same == K
    print(f"{len(cases)} past cases, the {K} most similar others for each (the case itself left out)\n")
    print(f"{'search':<10}{'same category':>16}{'share':>9}{'cases with all 5 right':>26}")
    for name, (same, seen, perfect) in totals.items():
        print(f"{name:<10}{f'{same} of {seen}':>16}{same / seen:>9.2%}{f'{perfect} of {len(cases)}':>26}")
    print(f"\nhybrid returns a different set of five than vector search for {differ} of {len(cases)} cases")
    better = totals["hybrid"][0] / totals["hybrid"][1] - totals["vector"][0] / totals["vector"][1]
    print(f"hybrid minus vector: {better:+.2%} -> " + ("hybrid is better: worth building" if better > 0 else "no gain: keep vector search alone"))


if __name__ == "__main__":
    main()
