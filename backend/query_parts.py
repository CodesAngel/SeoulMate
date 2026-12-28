"""Splits a search into what it wants and what it doesn't (issue #4, items 5, 7 and 8).

- "romance without love triangle": wants "romance", not "love triangle"
- "like Goblin but funny": like "Goblin", with the twist "funny"
- "director Shin Won Ho": the person behind the camera, not the actor of that name
"""

import re

# Moods that describe the noun after them: "not sad romance" still wants romance.
MOODS = {
    "sad", "dark", "scary", "intense", "violent", "gory", "bloody", "depressing", "tragic", "heavy",
    "emotional", "funny", "cheesy", "boring", "slow", "creepy", "gloomy",
}
# The mood filter's own words for some of them.
MOOD_GROUPS = {
    "depressing": "sad", "tragic": "sad", "gloomy": "sad", "violent": "intense", "gory": "intense",
    "bloody": "intense", "creepy": "scary",
}
# After "not sad ...": words that name nothing to search for.
EMPTY_NOUNS = {
    "drama", "dramas", "kdrama", "kdramas", "ending", "endings", "end", "one", "ones", "scene", "scenes",
    "series", "show", "shows", "stories", "story", "stuff", "things",
}
LEADING_WORDS = r"^(?:(?:a|an|any|the|all|too|so|very|much|many|overly|really|that|about|set in|in|on)\s+)+"
EXCLUSION = re.compile(
    r"(?:\b(?:and|but|with|has|have|having|is|are|it'?s|that|which)\s+)*"
    r"\b(?:(?P<sure>without|except(?:\s+for)?|excluding|exclude|minus)|not|no|isn'?t|aren'?t|less)\s+"
    # "not yet aired", "no more than 16 episodes" are limits, not things to leave out
    r"(?!(?:yet|aired|released|more|less|fewer|longer|later|earlier|only|just)\b)"
    r"(?P<what>.+?)(?=\s*(?:[,.;!?]|\bbut\b|\bwith\b|$))"
)


def split_exclusions(query: str):
    """(wanted text, [(thing to leave out, sure)]).

    `sure` is False after "not"/"no", which can also belong to a story ("a man who
    can not die"): the caller only follows those when it knows the thing named.
    """
    excluded, kept = [], []

    def take(match):
        kept_here = []
        for item in re.split(r"\s+(?:and|or|nor)\s+|\s*/\s*", match.group("what")):
            item = re.sub(LEADING_WORDS, "", item.strip())
            words = item.split()
            if words and words[0] in MOODS and any(w not in EMPTY_NOUNS for w in words[1:]):
                kept_here.append(" ".join(words[1:]))
                item = words[0]
            if item:
                excluded.append((item, bool(match.group("sure"))))
        kept.extend(kept_here)
        return " " + " ".join(kept_here) + " "

    wanted = EXCLUSION.sub(take, query.lower().replace("’", "'"))
    wanted = re.sub(r"^(?:\s|[,.;!?]|(?:but|and|or)\b)+|(?:\s|[,.;!?]|\b(?:but|and|or|with))+$", "", wanted)
    return " ".join(wanted.split()), excluded


# "like X but Y": the words between the title and what should be different
TWIST = re.compile(r"\s*,?\s+(?:but|except|only|(?=with (?:more|less|a|an)\b)|(?=without\b))\s*", re.I)
# Comparisons with the named drama, as things to want or leave out
COMPARISONS = {
    "happier": "not sad", "lighter": "not dark", "sadder": "sad", "darker": "dark", "scarier": "scary",
    "funnier": "funny", "more romantic": "romance",
}


def twist_splits(text: str):
    """Every (title, twist) reading of "Goblin but funny", longest title first."""
    cuts = [(text[: m.start()].strip(), text[m.end() :].strip()) for m in TWIST.finditer(text)]
    return [(name, twist) for name, twist in reversed(cuts) if name and twist]


def plain_twist(twist: str) -> str:
    """The twist as ordinary search words: "happier" -> "not sad"."""
    twist = twist.lower().strip(" .!?")
    for word, meaning in COMPARISONS.items():
        twist = re.sub(rf"\b{word}\b", meaning, twist)
    twist = re.sub(r"\bless\s+", "not ", twist)
    return re.sub(r"^(?:it'?s\s+|make it\s+|with\s+)*(?:more\s+|a\s+|an\s+|set in\s+)*", "", twist)


DIRECTOR_CUE = r"\b(?:director|directors|directed|filmmaker|pd)\b(?:\s+by\b)?(?:'s\b)?"


def person_key(name: str) -> str:
    """One key for the usual romanizations: Kim Won Seok / Kim Won Suk, Jun / Joon."""
    return re.sub(r"eo|oo|ou", "u", re.sub(r"[^a-z]", "", name.lower()))


class DirectorFinder:
    def __init__(self, directors, actors):
        self.by_key = {}
        for name in directors:
            if len(name.split()) >= 2:
                self.by_key.setdefault(person_key(name), name)
        self.actor_keys = {person_key(name) for name in actors}

    def find(self, query: str, filler):
        """(director, rest of the query). Without the word "director" the search must be
        nothing but the name, and not an actor's name too."""
        text = query.lower().replace("’", "'")
        cued = bool(re.search(DIRECTOR_CUE, text))
        rest = re.sub(DIRECTOR_CUE, " ", text) if cued else text
        words = re.findall(r"[^\s,.!?]+", rest)
        for size in (4, 3, 2):
            for start in range(len(words) - size + 1):
                key = person_key("".join(words[start : start + size]))
                name = self.by_key.get(key)
                left = [w for w in words[:start] + words[start + size :]]
                if name and (cued or (key not in self.actor_keys and all(w in filler for w in left))):
                    return name, " ".join(w for w in left if w not in {"by", "from", "of"})
        return None, query
