from ..config import cfg
from .base import Source
from .jsonminer import JsonMiner
from .qasa import Qasa


def enabled_sources() -> list[Source]:
    s = cfg()["sources"]
    out: list[Source] = []
    if s.get("qasa"):
        out.append(Qasa())
    out += [JsonMiner(x["name"], x["url"]) for x in s.get("jsonminer") or []]
    return out
