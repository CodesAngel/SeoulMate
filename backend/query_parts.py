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
LEADING_WORDS = r"^(?:(?:a|an|any|anything|something|the|all|too|so|very|much|many|overly|really|that|about|set in|in|on)\s+)+"
EXCLUSION = re.compile(
    r"(?:\b(?:and|but|with|has|have|having|is|are|it'?s|that|which)\s+)*"
    r"\b(?:(?P<sure>without|except(?:\s+for)?|excluding|exclude|minus)|not|no|isn'?t|aren'?t|less|(?:i\s+)?(?:(?:don'?t|do not) want|hate|dislike|can'?t stand))\s+"
    # "not yet aired", "no more than 16 episodes" are limits, not things to leave out
    r"(?!(?:yet|aired|released|more|less|fewer|longer|later|earlier|only|just)\b)"
    r"(?P<what>.+?)(?=\s*(?:[,.;!?]|\b(?:but|with|no|not|without)\b|$))"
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
    "happier": "not sad", "lighter": "not dark", "sadder": "sad", "darker": "dark", "scarier": "scary", "sweeter": "romance",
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


# "I just finished X", "what to watch after X", "if I liked X": X is what to go by.
SEEN = re.compile(
    r"\b(?:fav(?:ou?rite)?(?:\s+(?:k-?)?(?:drama|show|series))?\s+(?:is|was)|finished|binged|watched|completed|loved|liked|enjoyed|obsessed with|after)\s+(?:watching\s+|the\s+drama\s+)?(?P<rest>.+)$",
    re.I,
)
# What they want now, after the drama's name: "... and want something funny"
WANTS = re.compile(
    r"\b(?:want|need|looking for|give me|recommend(?: me)?)\s+(?:to watch\s+)?(?:something|a drama|one)?\s*(?P<twist>.+)$", re.I
)


def seen_title(query: str, is_title):
    """(title, twist) when the search tells which drama was just seen, else (None, "").

    `is_title(words)` returns the catalog title for exactly those words, or None.
    """
    seen = SEEN.search(query)
    if not seen or (
        # "life after ..." is a story; "what to watch after ..." asks what is next
        seen.group(0).lower().startswith("after") and not re.search(r"\b(?:watch|next)\b", query, re.I)
    ):
        return None, ""
    words = seen.group("rest").split()
    for size in range(len(words), 0, -1):
        title = is_title(" ".join(words[:size]).strip(" ,.!?"))
        if title:
            wants = WANTS.search(" ".join(words[size:]))
            twist = wants.group("twist").strip(" .!?") if wants else ""
            return title, "" if twist.lower() in {"next", "similar", "more", "else", "like it"} else plain_twist(twist)
    return None, ""


# A job as fans type it -> the start of the catalog's "... Female Lead" tags
JOBS = {
    "lawyer": ("lawyer", "attorney"), "attorney": ("lawyer", "attorney"), "prosecutor": ("prosecutor",),
    "judge": ("judge",), "doctor": ("doctor", "surgeon", "neurosurgeon"), "surgeon": ("surgeon", "neurosurgeon"),
    "nurse": ("nurse",), "psychiatrist": ("psychiatrist",), "detective": ("detective",),
    "cop": ("police officer", "detective"), "police": ("police officer", "detective"), "policeman": ("police officer",),
    "policewoman": ("police officer",), "ceo": ("company president (ceo)",), "chef": ("chef",), "cook": ("chef",),
    "teacher": ("teacher",), "professor": ("professor",), "reporter": ("reporter", "journalist"),
    "journalist": ("reporter", "journalist"), "writer": ("writer", "screenwriter"), "screenwriter": ("screenwriter",),
    "actor": ("actor",), "actress": ("actress",), "idol": ("idol",), "singer": ("singer",), "musician": ("musician",),
    "athlete": ("athlete", "former athlete"), "spy": ("spy",), "gangster": ("gangster",), "king": ("king",),
    "prince": ("prince",), "princess": ("princess",), "student": ("student",), "soldier": ("soldier",),
    "designer": ("fashion designer",), "producer": ("producer",), "profiler": ("criminal profiler",),
    "secretary": ("secretary",), "bodyguard": ("bodyguard",), "vampire": ("vampire",), "ceos": ("company president (ceo)",),
}
JOB = "|".join(sorted(JOBS, key=len, reverse=True))
FEMALE = r"(?:female leads?|heroine|fl|main girl|main woman|(?:lead )?actress|she(?:'s)?)"
MALE = r"(?:male leads?|hero|ml|main guy|main man|(?:lead )?actor|he(?:'s)?)"
BETWEEN = r"(?:\s+(?:is|who|who's|that|plays|playing|works|working|as|being|a|an|the|character|was|be))*\s+"


def lead_job(query: str):
    """The tags for "female lead is a lawyer" / "female lawyer": the catalog notes which
    lead has the job. Empty when the search doesn't say."""
    text = query.lower().replace("’", "'")
    found = []
    for role, lead, adjective in (("female", FEMALE, r"(?:female|woman|women|lady)"), ("male", MALE, r"male")):
        for pattern in (
            rf"\b{lead}{BETWEEN}(?P<job>{JOB})s?\b",
            rf"\b(?P<job>{JOB})\s+{lead}\b",
            rf"\b{adjective}\s+(?P<job>{JOB})s?\b",
        ):
            match = re.search(pattern, text)
            if match:
                found.append({f"{job} {role} lead" for job in JOBS[match.group("job")]})
                break
    return found


SERIES = re.compile(r"^(?:the\s+|all\s+|of\s+)*(?P<name>.+?)\s+(?:drama\s+)?(?:series|franchise|seasons)$", re.I)
ALL_OF = re.compile(r"^(?:all|every)\s+(?:of\s+)?(?:the\s+)?(?P<name>.+?)\s+(?:dramas?|shows?)$", re.I)
# "director of The Glory", "who directed Signal", "same director as Signal"
DIRECTOR_OF = re.compile(
    r"\b(?:directors?\s+(?:of|behind|who made)|who\s+(?:directed|made)|same\s+director\s+as)\s+(?P<title>.+?)[\s?.!]*$", re.I
)


# "writer of Goblin", "who wrote Signal", "same writer as My Mister"
WRITER_OF = re.compile(
    r"\b(?:(?:screen|script)?writers?\s+(?:of|behind|who\s+wrote)|who\s+wrote|same\s+(?:screen|script)?writers?\s+as)\s+(?P<title>.+?)[\s?.!]*$",
    re.I,
)
WRITER_CUE = r"\b(?:(?:screen|script)?writers?|written|penned|wrote)\b(?:\s+by\b)?(?:'s\b)?"
# Writers known by a shared name
WRITER_NICKNAMES = {r"\b(?:the\s+)?hong sisters?\b": ("Hong Jeong Eun", "Hong Mi Ran")}
DIRECTOR_CUE = r"\b(?:director|directors|directed|filmmaker|pd|made(?=\s+by\b))\b(?:\s+by\b)?(?:'s\b)?"


def person_key(name: str) -> str:
    """One key for the usual romanizations: Kim Won Seok / Kim Won Suk, Jun / Joon."""
    return re.sub(r"eo|oo|ou", "u", re.sub(r"[^a-z]", "", name.lower()))


class DirectorFinder:
    """Finds a director's name in a search, or a writer's with cue=WRITER_CUE.

    `credits`: name -> number of dramas made (needed for "by <name>" and for names an
    actor shares); `actors`: cast names, with their number of dramas when known.
    """

    def __init__(self, credits, actors, cue=DIRECTOR_CUE, names_stand_alone=False):
        self.cue = cue
        self.names_stand_alone = names_stand_alone
        self.credits = credits if isinstance(credits, dict) else {}
        self.by_key = {}
        for name in sorted(credits, key=lambda n: (-self.credits.get(n, 0), n)):
            if len(name.split()) >= 2:
                self.by_key.setdefault(person_key(name), name)
        self.actor_keys = {person_key(name) for name in actors}
        self.actor_credits = {}
        for name, count in (actors.items() if isinstance(actors, dict) else ()):
            self.actor_credits[person_key(name)] = max(count, self.actor_credits.get(person_key(name), 0))

    def _known_for_it(self, name, key):
        """An actor's name too, but far better known for making dramas: Park Ji Eun wrote
        Crash Landing on You, and an actor of that name has one credit."""
        made = self.credits.get(name, 0)
        return key not in self.actor_keys or (made >= 3 and made >= 3 * self.actor_credits.get(key, made))

    def find(self, query: str, filler):
        """(director, rest of the query). Without the word "director" the search must be
        nothing but the name, and not an actor's name too."""
        text = query.lower().replace("’", "'")
        cued = bool(re.search(self.cue, text))
        rest = re.sub(self.cue, " ", text) if cued else text
        words = re.findall(r"[^\s,.!?]+", rest)
        for size in (4, 3, 2):
            for start in range(len(words) - size + 1):
                if any(re.search(r"\d", word) for word in words[start : start + size]):
                    continue  # "Kim Eun Sook 2016": the year is not part of the name
                key = person_key("".join(words[start : start + size]))
                name = self.by_key.get(key)
                left = [w for w in words[:start] + words[start + size :]]
                if not name:
                    continue
                # "thrillers by Kim Eun Hee", unless the name is better known as an actor's
                by = start > 0 and words[start - 1] == "by" and (
                    self.credits.get(name, 0) > self.actor_credits.get(key, 0)
                )
                only_name = self._known_for_it(name, key) and all(w in filler or w == "by" for w in left)
                # "Kim Eun Sook horror": a full name with several dramas needs no other hint
                full_name = (
                    self.names_stand_alone and size == len(name.split()) == 3
                    and self.credits.get(name, 0) >= 3 and self._known_for_it(name, key)
                )
                if cued or by or only_name or full_name:
                    return name, " ".join(w for w in left if w not in {"by", "from", "of", "who"})
        return None, query
