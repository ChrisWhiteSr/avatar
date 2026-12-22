"""A round ends on a pass or after one rebuttal apiece."""
import re
from difflib import SequenceMatcher


def order(text, roles):
    for i, role in enumerate(roles):
        name = re.escape(role["name"])
        if re.match(rf"^(?:hey[, ]+)?{name}(?:[,!:]|\s+(?:can|could|would|what|why|how|do|tell|please|go|you)\b|[?.]?$)", text, re.I):
            return [i, 1-i]
    return [0, 1, 0, 1]


def echo(text, recent, live=False):
    """Is this what the microphone would pick up from the speakers? live: they are talking right now."""
    words = re.findall(r"\w+", text.lower())
    heard = re.findall(r"\w+", recent.lower())
    if live and len(words) > 2 and f" {' '.join(words)} " in f" {' '.join(heard)} ":
        return True
    if not words or words[0] in ("wait", "stop"):
        return False
    if len(words) < 5:
        return words == heard  # a whole short reply, not a few words quoted back
    match = SequenceMatcher(None, words, heard, autojunk=False).find_longest_match()
    start = max(0, match.b - match.a)
    return SequenceMatcher(None, words, heard[start:start+len(words)]).ratio() >= .84


def permission(text, sending, name=""):
    """Did the human's own words ask for a job, or agree to send one? The other speaker's words never count.
    The model still has to judge what was meant, this only stops it acting on nothing."""
    if name:
        text = re.sub(rf"^(?:hey[, ]+)?{re.escape(name)}[,!: ]+", "", text, flags=re.I)
    if sending:
        return bool(re.match(r"(?:(?:ok|okay|alright|all right|perfect|great|cool|good)[,.! ]+)?(?:yes|yeah|yep|yup|sure|ok|okay|absolutely|definitely|do it|send (?:it|that)|go ahead|go for it|sounds good|please do|perfect)\b", text, re.I)
                    and not re.search(r"\b(?:no|not|don't|do not|wait|hold on|cancel|but)\b", text.replace("’", "'"), re.I))
    return bool(re.search(r"\b(?:build|fix|implement|change|add|create|draft|make|update|remove|write|set up|job|agents?|have (?:claude|astra)|(?:ask|tell|get|send) \w+ to)\b", text, re.I))
