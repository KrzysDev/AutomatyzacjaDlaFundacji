import json
from pathlib import Path

DEFAULT_WEIGHTS = {
    "high": 5,
    "medium": 2,
    "context": 2,
    "exclude": -10,
}

# Maksymalny łączny bonus z ogólnych słów kontekstowych (np. "nabór" + "dotacj" + "konkurs ofert"),
# aby sam żargon grantowy bez powiązania tematycznego nie przepuszczał nieistotnych konkursów.
CONTEXT_MAX_BONUS = 2


class RelevanceFilter:
    """Ocenia trafność aktów prawnych i newsów na podstawie wagowanych słów kluczowych z JSON."""

    def __init__(self, keywords_path: Path):
        data = json.loads(Path(keywords_path).read_text(encoding="utf-8"))
        weights = data.get("weights", DEFAULT_WEIGHTS)
        self.tiers = {
            tier: (
                weights.get(tier, DEFAULT_WEIGHTS[tier]),
                [kw.strip().casefold() for kw in data.get(tier, []) if kw.strip()],
            )
            for tier in ("high", "medium", "context", "exclude")
        }

    def score_item(
        self,
        title: str = "",
        keywords: list[str] | str | None = None,
        text: str = "",
    ) -> dict:
        if keywords is None:
            kw_list = []
        elif isinstance(keywords, str):
            kw_list = [keywords]
        else:
            kw_list = [kw for kw in keywords if isinstance(kw, str)]

        haystack = " ".join([title, *kw_list, text]).casefold()

        score = 0
        context_score = 0
        matched: list[str] = []
        excluded: list[str] = []

        for tier, (weight, words) in self.tiers.items():
            for kw in words:
                if kw in haystack:
                    if tier == "exclude":
                        score += weight
                        excluded.append(kw)
                    elif tier == "context":
                        context_score += weight
                        matched.append(kw)
                    else:
                        score += weight
                        matched.append(kw)

        score += min(context_score, CONTEXT_MAX_BONUS)

        return {
            "score": score,
            "matched": matched,
            "excluded": excluded,
        }

    def filter_items(self, items: list[dict], min_score: int = 4) -> list[dict]:
        scored: list[dict] = []
        for item in items:
            extra_text = (
                ""
                if item.get("score_title_only")
                else (item.get("summary") or item.get("description") or item.get("text") or "")
            )
            result = self.score_item(
                title=item.get("title", ""),
                keywords=item.get("keywords", []),
                text=extra_text,
            )
            if result["score"] >= min_score:
                scored.append(
                    {
                        **item,
                        "relevance_score": result["score"],
                        "matched_keywords": result["matched"],
                    }
                )

        scored.sort(
            key=lambda it: (
                it["relevance_score"],
                it.get("date") or it.get("announcementDate") or "",
            ),
            reverse=True,
        )
        return scored

    def filter_eli_items(self, items: list[dict], min_score: int = 4) -> list[dict]:
        return self.filter_items(items, min_score=min_score)
