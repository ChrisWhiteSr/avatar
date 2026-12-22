"""A round ends on a pass or after one rebuttal apiece."""
import re
from difflib import SequenceMatcher


def order(text, roles):
    for i, role in enumerate(roles):
        name = re.escape(role["name"])
        if re.match(rf"^(?:hey[, ]+)?{name}(?:[,!:]|\s+(?:can|could|would|what|why|how|do|tell|please|go|you)\b|[?.]?$)", text, re.I):
            return [i, 1-i]
    return [0, 1, 0, 1]


def echo(text, recent):
    words = re.findall(r"\w+", text.lower())
    if not words or words[0] in ("wait", "stop"):
        return False
    heard = re.findall(r"\w+", recent.lower())
    if len(words) < 5:
        return words == heard  # a whole short reply, not a few words quoted back
    match = SequenceMatcher(None, words, heard, autojunk=False).find_longest_match()
    start = max(0, match.b - match.a)
    return SequenceMatcher(None, words, heard[start:start+len(words)]).ratio() >= .84


def permission(text, sending, name=""):
    if name:
        text = re.sub(rf"^(?:hey[, ]+)?{re.escape(name)}[,!: ]+", "", text, flags=re.I)
    if sending:
        return bool(re.fullmatch(r"(?:yes|yeah|send it|go ahead|yes[, ]+send it)[.! ]*", text, re.I))
    return bool(re.match(r"^(?:(?:please|can you|could you|would you) +)*(?:build|fix|implement|change|add|create|draft|ask (?:an? |the )?agent)\b", text, re.I))
