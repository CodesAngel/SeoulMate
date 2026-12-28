"""Limits on the catalog named in a search: years and episode counts ("best thriller
of 2023", "short drama under 10 episodes"), ratings ("rated above 9"), networks
("tvN dramas"), where the story comes from ("based on a webtoon"), "underrated",
"completed" and "upcoming".
"""

import re
from dataclasses import dataclass
from datetime import date

FIRST_YEAR, LAST_YEAR = 1950, 2099
MAX_EPISODES = 10_000
WEEKEND_EPISODES = 10  # what "binge in a weekend" allows
SHORT_EPISODES = 12  # "something short"
VERY_SHORT_EPISODES = 8  # "something really short"

YEAR = r"(?:19[5-9]\d|20\d\d)"
# "'90s", "90s", "1990s", "2000s", "00s"
DECADE = r"(?:(early|mid|late)[\s-]+)?(?<!\d)'?((?:19|20)?[0-9]0)'?s\b"
# The story's time, not when it aired: "set in the 1990s"
SETTING = rf"\b(?:set|sets|setting|based|happens|happening|takes? place|taking place)\s+(?:in|during|around)\s+(?:the\s+)?(?:(?:early|mid|late)[\s-]+)?'?\d{{2,4}}'?s?\b"

EPISODES = r"(?:episodes?|eps?)\b"
LESS = r"(?:under|less than|fewer than|below|shorter than)"
AT_MOST = r"(?:up to|at most|max(?:imum)?(?: of)?|no more than|not more than|within)"
MORE = r"(?:more than|over|above|longer than)"
AT_LEAST = r"(?:at least|min(?:imum)?(?: of)?|no less than|no fewer than)"
ABOUT = r"(?:about|around|approximately|roughly)"

# Search word -> how the catalog's Network field starts.
NETWORKS = {
    r"tvn": "tvN",
    r"jtbc": "JTBC",
    r"sbs": "SBS",
    r"mbc": "MBC",
    r"kbs\s*2": "KBS2",
    r"kbs\s*1": "KBS1",
    r"kbs": "KBS",
    r"ocn": "OCN",
    r"ena": "ENA",
    r"mbn": "MBN",
    r"netflix": "Netflix",
    r"tving": "TVING",
    r"wavve": "Wavve",
    r"disney\s*(?:\+|plus)": "Disney+",
    r"coupang(?:\s*(?:play|tv))?": "Coupang",
    r"tv\s*chosun": "TV Chosun",
}
# Search word -> the origins (see drama_origins in catalog_facts.py) that answer it.
ORIGINS = {
    r"web[\s-]?(?:toon|comic)s?": ("webtoon",),
    r"manhwas?": ("manhwa", "webtoon"),
    r"comics?(?:\s+books?)?": ("webtoon", "manhwa", "manga"),
    r"mangas?": ("manga",),
    r"web[\s-]?novels?": ("web novel",),
    r"(?:novels?|books?)": ("novel", "web novel"),
    r"(?:true|real)[\s-]+(?:life\s+)?(?:story|stories|events?|crimes?|cases?)": ("true story",),
}
ORIGIN_LABELS = {
    "webtoon": "based on a webtoon", "manhwa": "based on a manhwa", "manga": "based on a manga",
    "web novel": "based on a web novel", "novel": "based on a novel", "true story": "based on a true story",
}
GENRE_WORDS = r"romances?|rom-?coms?|thrillers?|comed(?:y|ies)|action|fantasy|horror|myster(?:y|ies)|crime|historical|melodramas?"
BASED_ON = (
    r"(?:(?:that|which)\s+)?(?:(?:is|are|was|were)\s+)?(?:based|adapted|adaptations?|remakes?|made|inspired)\s+"
    r"(?:up\s+)?(?:on|upon|off|from|of|by)\s+(?:(?:an?|the|popular|famous|hit|korean|some)\s+)*"
)
RATING_WORDS = r"\b(?:rated|ratings?|scored?|scores|stars?)\b"
UNDERRATED = r"\b(?:under-?rated|hidden[\s-]+gems?|lesser[\s-]+known|overlooked|under[\s-]the[\s-]radar)\b"
UPCOMING = r"\b(?:upcoming|unaired|unreleased|coming soon|airing soon|not (?:yet )?(?:aired|released)(?: yet)?)\b"
# "completed dramas", "shows that have ended". Not "I just finished Goblin".
COMPLETED = (
    r"\b(?:(?<!\bi )(?<!ve )(?<!\bjust )completed(?=\s+(?:[\w-]+\s+){0,3}(?:k-?)?(?:dramas?|shows?|series|ones?|" + GENRE_WORDS + r")\b)"
    r"|(?:already\s+|has\s+|have\s+)*(?:finished|done|completed)\s+airing"
    r"|(?:already|fully|has|have)\s+(?:completed|ended|finished|aired|released)(?=\s*(?:$|[,.!?]|k?-?dramas?\b|shows?\b|series\b))"
    r"|not\s+(?:still\s+|currently\s+)?(?:ongoing|airing))\b"
)

# Words that say nothing about the story. With only these left, rank by quality.
FILLER = set(
    "a about actually after aired airing all an and any are best binge binged bingeable can completed could "
    "drama dramas ended episode episodes ep eps famous find finish finished for from give good "
    "great have highly i in is it k kdrama kdramas korean list long made me most must my network of "
    "on one original originals please popular rated recommend released see series short show shows some something "
    "still that the there these to top tv want watch watched watching what which with year years".split()
)


@dataclass(frozen=True)
class QueryLimits:
    years: tuple[tuple[int, int], ...] = ()  # allowed ranges, any of them
    years_label: str = ""
    episodes: tuple[int, int] | None = None
    episodes_label: str = ""
    rating: tuple[float, bool] | None = None  # lowest rating, and whether it counts itself
    rating_label: str = ""
    networks: tuple[str, ...] = ()
    underrated: bool = False
    upcoming: bool = False
    origins: tuple[str, ...] = ()  # "webtoon", "novel"..., any of them
    completed: bool = False
    only_limits: bool = False  # the search names no story, genre or person

    def __bool__(self):
        return bool(self.labels)

    @property
    def labels(self) -> dict[str, str]:
        """Limit name -> how to say it, for the limits this search has."""
        labels = {
            "years": self.years_label if self.years else "",
            "episodes": self.episodes_label if self.episodes else "",
            "rating": self.rating_label if self.rating else "",
            "networks": f"on {' or '.join(self.networks)}" if self.networks else "",
            "underrated": "rated highly by few viewers" if self.underrated else "",
            "upcoming": "still to air" if self.upcoming else "",
            "origins": ORIGIN_LABELS[self.origins[0]] if self.origins else "",
            "completed": "finished airing" if self.completed else "",
        }
        return {name: label for name, label in labels.items() if label}

    def rating_fits(self, rating: float) -> bool:
        low, included = self.rating
        return rating > low or (included and rating == low)

    def network_fits(self, network) -> bool:
        names = [name.strip().casefold() for name in str(network or "").split(",")]
        return any(name.startswith(wanted.casefold()) for name in names for wanted in self.networks)

    def year_distance(self, aired_years) -> int:
        """0 if the drama aired in an allowed year, else how many years off (unknown: far off)."""
        if not aired_years:
            return LAST_YEAR
        first, last = min(aired_years), max(aired_years)
        return min(max(low - last, first - high, 0) for low, high in self.years)

    def episode_distance(self, count: int) -> int:
        if count <= 0:
            return MAX_EPISODES
        low, high = self.episodes
        return max(low - count, count - high, 0)


def _decade(match):
    part, digits = match.group(1), match.group(2)
    if len(digits) == 4:
        start = int(digits)
    else:
        start = (1900 if int(digits) >= 50 else 2000) + int(digits)
    low, high = {"early": (0, 3), "mid": (4, 6), "late": (7, 9)}.get(part, (0, 9))
    label = f"{part} {start}s" if part else f"{start}s"
    return (start + low, start + high), f"the {label}"


def _years(text):
    """(ranges, label, text without the year words)"""
    found = re.search(rf"\b(?:between|from)?\s*({YEAR})\s*(?:-|–|to|and|until|through)\s*({YEAR})\b", text)
    if found and (re.match(r"\s*(?:between|from)", found.group(0)) or " and " not in found.group(0)):
        low, high = sorted((int(found.group(1)), int(found.group(2))))
        return ((low, high),), f"{low}–{high}", text.replace(found.group(0), " ")
    today = date.today().year
    found = re.search(r"\b(this|last) year(?:'s)?\b", text)
    if found:
        year = today - (found.group(1) == "last")
        return ((year, year),), str(year), text.replace(found.group(0), " ")
    found = re.search(r"\b(?:in |from |of )?(?:the )?(?:last|past) (\d{1,2}) years\b", text)
    if found:
        year = today - int(found.group(1))
        return ((year, LAST_YEAR),), f"since {year}", text.replace(found.group(0), " ")
    point = rf"(?:the\s+)?({YEAR})\b(?!'?s)"
    for words, bounds, label in (
        (r"(?:before|prior to|older than)", lambda y: (FIRST_YEAR, y - 1), "before {}"),
        (r"(?:after|newer than)", lambda y: (y + 1, LAST_YEAR), "after {}"),
        (r"since", lambda y: (y, LAST_YEAR), "since {}"),
    ):
        found = re.search(rf"\b{words}\s+{point}", text)
        if found:
            year = int(found.group(1))
            return (bounds(year),), label.format(year), text.replace(found.group(0), " ")
    ranges, labels = [], []
    for found in re.finditer(DECADE, text):
        years, label = _decade(found)
        ranges.append(years)
        labels.append(label)
    rest = re.sub(DECADE, " ", text)
    for found in re.finditer(rf"\b{YEAR}\b", rest):
        ranges.append((int(found.group(0)), int(found.group(0))))
        labels.append(found.group(0))
    return tuple(ranges), " or ".join(labels), re.sub(rf"\b{YEAR}\b", " ", rest)


def _episodes(text):
    """((low, high), label, text without the episode words)"""
    patterns = (
        (rf"\b(\d+)\s*(?:-|–|to)\s*(\d+)\s*-?\s*{EPISODES}", lambda a, b: (min(a, b), max(a, b)), "{}–{} episodes"),
        (rf"\bbetween\s+(\d+)\s+and\s+(\d+)\s+{EPISODES}", lambda a, b: (min(a, b), max(a, b)), "{}–{} episodes"),
        (rf"\b{AT_MOST}\s+(\d+)\s*{EPISODES}", lambda n: (1, n), "up to {} episodes"),
        (rf"\b(\d+)\s*{EPISODES}\s+(?:or\s+)?(?:less|fewer|max|maximum|at most)\b", lambda n: (1, n), "up to {} episodes"),
        (rf"\b(\d+)\s+or\s+(?:less|fewer)\s+{EPISODES}", lambda n: (1, n), "up to {} episodes"),
        (rf"\b{AT_LEAST}\s+(\d+)\s*{EPISODES}", lambda n: (n, MAX_EPISODES), "at least {} episodes"),
        (rf"\b(\d+)\s*\+\s*{EPISODES}", lambda n: (n, MAX_EPISODES), "at least {} episodes"),
        (rf"\b(\d+)\s*(?:{EPISODES}\s+)?or\s+more\b(?:\s+{EPISODES})?", lambda n: (n, MAX_EPISODES), "at least {} episodes"),
        (rf"\b{LESS}\s+(\d+)\s*{EPISODES}", lambda n: (1, n - 1), "under {} episodes"),
        (rf"\b{MORE}\s+(\d+)\s*{EPISODES}", lambda n: (n + 1, MAX_EPISODES), "over {} episodes"),
        (rf"\b{ABOUT}\s+(\d+)\s*{EPISODES}", lambda n: (max(n - 2, 1), n + 2), "about {} episodes"),
        # "season 2 episode 5" is one episode, not a length
        (rf"(?<!season )\b(\d+)\s*-?\s*{EPISODES}", lambda n: (n, n), "{} episodes"),
    )
    for pattern, bounds, label in patterns:
        found = re.search(pattern, text)
        if found and "episode" not in found.group(0) and not re.search(r"\bep", found.group(0)):
            continue  # "2 or more" without the word episodes
        if found:
            numbers = [int(n) for n in found.groups()]
            low, high = bounds(*numbers)
            if high >= 1:
                return (low, high), label.format(*numbers), text.replace(found.group(0), " ")
    found = re.search(
        r"\b(?:(?:something|anything|one|ones|(?:dramas?|shows?)\s+that(?:'s|\s+is|\s+are))\s+)?"
        r"(?P<very>(?:(?:really|very|super|extremely|ultra)[\s-]+)+)?short\b(?!\s+(?:hair|temper|film|stor|people|m[ae]n|wom[ae]n|g(?:uy|irl)))",
        text,
    )
    if found and (found.group("very") or not found.group(0).startswith("short")):
        most = VERY_SHORT_EPISODES if found.group("very") else SHORT_EPISODES
        return (1, most), f"up to {most} episodes", text.replace(found.group(0), " ")
    found = re.search(r"\bquick\s+(?:watch|binge)\b", text)
    if found:
        return (1, SHORT_EPISODES), f"up to {SHORT_EPISODES} episodes", text.replace(found.group(0), " ")
    found = re.search(r"\b(?:in|over|for)?\s*(?:a|one|the|this|single)?\s*(?:weekend|sitting)\b", text)
    if found:
        return (1, WEEKEND_EPISODES), f"up to {WEEKEND_EPISODES} episodes", text.replace(found.group(0), " ")
    return None, "", text


def _rating(text):
    """((lowest, included), label, text without the rating words)"""
    if not re.search(RATING_WORDS, text):
        return None, "", text
    number = r"(?:a\s+)?(\d{1,2}(?:\.\d+)?)(?![\d.]*\d)(?:\s*/\s*10|\s+out of 10)?"
    for pattern, included in (
        (rf"\b(?:above|over|more than|higher than|greater than|better than)\s+{number}", False),
        (rf"\b(?:at least|min(?:imum)?(?: of)?)\s+{number}", True),
        (rf"\b{number}\s*(?:\+|(?:and|or)\s+(?:above|higher|up|over|more|better)\b)", True),
    ):
        found = re.search(pattern, text)
        if found and 0 < float(found.group(1)) <= 10:
            label = f"rated {found.group(1)} or higher" if included else f"rated above {found.group(1)}"
            rest = re.sub(RATING_WORDS, " ", text.replace(found.group(0), " "))
            return (float(found.group(1)), included), label, rest
    return None, "", text


def _networks(text):
    """(networks, text without them). "not on Netflix" is not a search for Netflix."""
    found = []
    for pattern, name in NETWORKS.items():
        match = re.search(rf"(?<!\w)(?<!not )(?<!not on )(?<!no )(?<!without )(?<!except ){pattern}(?!\w)", text)
        if match:
            found.append(name)
            text = text.replace(match.group(0), " ")
    return tuple(found), text


def _origins(text):
    """(origins, text without them) for "based on a webtoon", "webtoon adaptation"."""
    for word, origins in ORIGINS.items():
        patterns = [rf"\b{BASED_ON}{word}\b", rf"\b{word}[\s-]+(?:based|adaptations?|adapted)\b"]
        if origins == ("true story",):
            patterns.append(r"\btrue[\s-]+(?:story|stories|events?|crimes?)\b")
        elif "webtoon" in origins:
            # "webtoon dramas", or nothing but "webtoon"
            patterns += [rf"\b{word}(?=\s+(?:k-?)?(?:dramas?|series|shows?|{GENRE_WORDS})\b)", rf"^\W*(?:best\s+|top\s+|good\s+)?{word}\W*$"]
        for pattern in patterns:
            # "a webtoon artist" is a job, "a webtoon world" a setting
            found = re.search(pattern + r"(?!\s+(?:artist|writer|author|creator|world))", text)
            if found:
                return origins, text.replace(found.group(0), " ")
    return (), text


def parse_query_limits(query: str, title_years=frozenset()) -> QueryLimits:
    """Limits named in the query. `title_years` holds word-year pairs from catalog
    titles ("reply 1988", "school 2015"): those years are names, not limits."""
    text = query.lower().replace("’", "'")
    text = re.sub(SETTING, " story ", text)
    for pair in title_years:
        if pair in text:
            text = re.sub(rf"\b{re.escape(pair)}\b", " title ", text)
    episodes, episodes_label, text = _episodes(text)
    years, years_label, text = _years(text)
    rating, rating_label, text = _rating(text)
    networks, text = _networks(text)
    origins, text = _origins(text)
    completed = bool(re.search(COMPLETED, text))
    if completed:
        text = re.sub(COMPLETED, " ", text)
    underrated, upcoming = bool(re.search(UNDERRATED, text)), bool(re.search(UPCOMING, text))
    text = re.sub(UPCOMING, " ", re.sub(UNDERRATED, " ", text))
    words = set(re.findall(r"[^\W\d_]+", text))
    return QueryLimits(
        years=years,
        years_label=years_label,
        episodes=episodes,
        episodes_label=episodes_label,
        rating=rating,
        rating_label=rating_label,
        networks=networks,
        underrated=underrated,
        upcoming=upcoming,
        origins=origins,
        completed=completed,
        only_limits=bool(
            years or episodes or rating or networks or underrated or upcoming or origins or completed
        )
        and words <= FILLER,
    )
