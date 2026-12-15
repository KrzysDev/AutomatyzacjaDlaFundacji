import json
from pathlib import Path


class SeenStateStore:
    """Przechowuje widziane adresy URL per źródło, aby zwracać wyłącznie nowości."""

    def __init__(self, state_path: Path):
        self.state_path = Path(state_path)

    def _load(self) -> dict[str, list[str]]:
        if not self.state_path.exists():
            return {}
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, OSError):
            return {}

    def _save(self, state: dict[str, list[str]]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(
            json.dumps(state, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def filter_unseen(self, items: list[dict], mark_seen: bool = True) -> list[dict]:
        state = self._load()
        unseen: list[dict] = []

        for item in items:
            source = item.get("source", "default")
            key = item.get("url") or item.get("id") or item.get("title")
            if not key:
                unseen.append(item)
                continue

            seen_for_source = state.setdefault(source, [])
            if key not in seen_for_source:
                unseen.append(item)
                if mark_seen:
                    seen_for_source.append(key)

        if mark_seen and unseen:
            self._save(state)

        return unseen
