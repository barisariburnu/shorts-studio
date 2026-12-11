"""Select public copy without changing the source dialogue or prayer."""
from . import core


SEARCH_CHANNELS = frozenset(("the-second-reply", "daybreak-prayer"))


def description(slug: str, cfg: dict, script: dict) -> str:
    """Use catalog copy when available and otherwise keep the approved script copy."""
    source = script.get("description", "")
    if slug not in SEARCH_CHANNELS or cfg.get("routes"):
        return source
    catalog = core.read(core.CHANNELS / slug / "descriptions.json", {})
    return catalog.get(script["title"], source)
