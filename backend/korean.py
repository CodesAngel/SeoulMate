"""Korean-script searches (issue #4, item 6): "사랑의 불시착", "박보영", "도깨비 같은 드라마".

The search model and the catalog work with English, so a Korean search is rewritten
as the same search in English: titles and people become their catalog names, common
search words are translated. Only 1 in 4 dramas has its Korean name in the catalog
in Hangul; most others have it in Latin letters ("Sarangui Bulsichak"), so names
are also compared by sound.
"""

import re
import unicodedata
from collections import defaultdict

from rapidfuzz.distance import OSA

HANGUL = re.compile(r"[가-힣]")
INITIALS = "g kk n d tt r m b pp s ss _ j jj ch k t p h".replace("_", "-").split()
VOWELS = "a ae ya yae eo e yeo ye o wa wae oe yo u wo we wi yu eu ui i".split()
FINALS = "- k k k n n n t l k m l l l p l m p p t t ng t t k t p t".split()

# How surnames are usually written, where that isn't the plain romanization
SURNAMES = {
    "박": "park", "이": "lee", "최": "choi", "정": "jung", "임": "lim", "유": "yoo", "노": "no",
    "안": "an", "오": "o", "우": "woo", "신": "shin", "심": "shim", "엄": "uhm", "조": "jo", "변": "byun",
    "구": "goo", "강": "kang", "김": "kim", "곽": "kwak", "권": "kwon", "전": "jun", "도": "do", "문": "moon",
}
# Second spellings of a surname, tried when the first finds nobody
OTHER_SURNAMES = {"임": ("im", "yim"), "조": ("cho", "zo"), "노": ("ro",), "이": ("yi", "rhee"), "유": ("ryu",), "전": ("jeon",)}
# Popular dramas whose Korean title the catalog has in no form
TITLES = {
    "더글로리": "The Glory", "글로리": "The Glory", "상속자들": "The Heirs", "더블유": "W",
    "녹두전": "The Tale of Nokdu", "약한영웅": "Weak Hero Class 1", "약한영웅클래스1": "Weak Hero Class 1",
    "약한영웅클래스2": "Weak Hero Class 2", "치즈인더트랩": "Cheese in the Trap", "연인": "My Dearest",
}
# Stage names that don't sound like the credited name
STAGE_NAMES = {
    "아이유": "IU", "비": "Rain", "수지": "Bae Suzy", "배수지": "Bae Suzy", "디오": "Doh Kyung Soo", "로운": "Ro Woon",
    "유이": "Uee", "나나": "Nana", "윤아": "Lim Yoon A", "임윤아": "Lim Yoon A", "크리스탈": "Krystal Jung",
    "혜리": "Lee Hye Ri", "서현": "Seo Hyun", "유진": "Eugene",
}
# Search words. An empty translation drops the word.
WORDS = {
    "로맨스": "romance", "멜로": "melodrama", "로코": "romcom", "로맨틱코미디": "romcom", "코미디": "comedy",
    "스릴러": "thriller", "액션": "action", "판타지": "fantasy", "미스터리": "mystery", "범죄": "crime",
    "공포": "horror", "호러": "horror", "사극": "sageuk", "시대극": "historical", "의학": "medical",
    "메디컬": "medical", "법정": "law", "수사": "investigation", "학원물": "school", "학교": "school",
    "청춘": "youth", "가족": "family", "스포츠": "sports", "음악": "music", "요리": "cooking",
    "복수": "revenge", "좀비": "zombie", "귀신": "ghost", "구미호": "gumiho", "뱀파이어": "vampire",
    "타임슬립": "time slip", "시간여행": "time travel", "계약결혼": "contract marriage", "첫사랑": "first love",
    "재벌": "chaebol", "연상연하": "noona romance", "삼각관계": "love triangle", "기억상실": "amnesia",
    "오피스": "office", "직장": "workplace", "의사": "doctor", "변호사": "lawyer", "검사": "prosecutor",
    "형사": "detective", "경찰": "police", "연쇄살인": "serial killer", "힐링": "healing", "슬픈": "sad",
    "웃긴": "funny", "재밌는": "best", "재미있는": "best", "무서운": "scary", "달달한": "sweet romance", "짧은": "short",
    "최고의": "best", "인기": "popular", "최신": "recent", "명작": "best", "숨은": "underrated",
    "웹툰": "webtoon", "웹소설": "web novel", "소설": "novel", "원작": "based", "실화": "true story",
    "완결": "completed", "완결된": "completed", "넷플릭스": "netflix", "티비엔": "tvn", "감독": "director", "작가": "writer", "배우": "actor",
    "드라마": "drama", "한국": "", "한드": "drama", "추천": "", "추천해줘": "", "작품": "drama", "나오는": "",
    "출연": "", "출연한": "", "나온": "", "주연": "", "년": "", "년도": "", "보고": "", "싶어": "",
    "사랑": "love", "이야기": "story", "남자주인공이죽는": "male lead dies",
    "남주가죽는": "male lead dies", "주인공이죽는": "main character dies",
}
LIKE = re.compile(r"^(.+?)\s*(?:이랑|랑|와|과|하고)?\s*(?:같은|비슷한|처럼|느낌의|느낌)(?:\s*거)?(?:\s+(.*))?$")
# "로맨스 없는" (without romance), "슬프지 않은" (not sad), "안 슬픈" (not sad)
WITHOUT = re.compile(r"(\S+?)(?:이|가)?\s*(?:없는|없이|빼고|말고)(?=\s|$)")
NOT_SAD = {"슬프지 않은": "not sad", "안 슬픈": "not sad", "무섭지 않은": "not scary", "안 무서운": "not scary"}
PARTICLES = r"(?:의|이|가|은|는|을|를|와|과|랑|도)$"


def _syllables(text):
    for char in text:
        if HANGUL.match(char):
            code = ord(char) - 0xAC00
            yield char, code // 588, code % 588 // 28, code % 28
        else:
            yield char, None, None, None


def romanize(text: str) -> str:
    """Letter-by-letter romanization, the way MyDramaList writes Korean titles."""
    out = []
    for char, first, vowel, last in _syllables(text):
        if first is None:
            out.append(char.lower())
        else:
            out.append((INITIALS[first] + VOWELS[vowel] + FINALS[last]).replace("-", ""))
    return "".join(out)


def romanize_name(text: str, surname: str = "") -> str:
    """A person's name the usual way: 김수현 -> kimsoohyun, 박보영 -> parkboyoung."""
    out = []
    for position, (char, first, vowel, last) in enumerate(_syllables(text)):
        if position == 0 and char in SURNAMES:
            out.append(surname or SURNAMES[char])
            continue
        start, middle, end = INITIALS[first], VOWELS[vowel], FINALS[last]
        if end == "-":
            middle = {"u": "oo", "yu": "yoo", "ui": "ee" if start == "h" else "ui"}.get(middle, middle)
        elif start != "-":
            middle = {"eo": "u", "yeo": "yu"}.get(middle, middle)  # 정 jung, 현 hyun
        elif middle == "yeo" and end == "ng":
            middle = "you"  # 영 young, but 연 yeon
        if start == "-" and VOWELS[vowel] in ("u", "wo"):
            middle = "woo" if middle in ("u", "oo") else middle  # 우 woo, 욱 wook
        if start == "-" and VOWELS[vowel] == "yu":
            middle = "yoo"
        if start == "s" and middle == "i":
            start = "sh"
        out.append((start + middle + end).replace("-", ""))
    return "".join(out)


def sound_key(text: str) -> str:
    """One spelling for the many romanizations: Bulsichag / Boolshichak -> pulsicak."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9]", "", text)
    for pattern, sound in (
        (r"yea", "ye"), (r"eui|ui|ee|yi", "i"), (r"eo|eu|oo|ou", "u"), (r"wu", "u"), (r"ae|ai", "e"), (r"oe", "we"), (r"sh", "s"),
        (r"ch|j|z", "c"), (r"[gq]", "k"), (r"d", "t"), (r"b", "p"), (r"r", "l"), (r"([a-z])\1+", r"\1"),
    ):
        text = re.sub(pattern, sound, text)
    return text


def script_key(text: str) -> str:
    """Letters and digits of any script: "오징어 게임" and "오징어게임" are the same."""
    return "".join(c for c in unicodedata.normalize("NFKC", str(text)).lower() if c.isalnum())


def _digits(text):
    return re.findall(r"\d+", text)


class KoreanSearch:
    def __init__(self, dramas, credits, directors, watchers, writers=()):
        """`credits`: cast name -> number of dramas; `watchers(drama)`: how popular it is."""
        known = {drama["Title"] for drama in dramas}
        self.by_script = {name: title for name, title in TITLES.items() if title in known}
        self.by_sound = defaultdict(list)
        for drama in sorted(dramas, key=watchers, reverse=True):
            names = [drama["Title"], *str(drama.get("Also Known As", "") or "").split(",")]
            for name in names:
                if not name.strip():
                    continue
                if not name.isascii():
                    self.by_script.setdefault(script_key(name), drama["Title"])
                # "Sseulsseulhago Chalranhashin: Dokkaebi" is known as either part
                for part in {name, *name.split(":")}:
                    key = sound_key(part)
                    if len(key) >= 3 and drama["Title"] not in self.by_sound[key]:
                        self.by_sound[key].append(drama["Title"])
        self.actors = self._people(credits)
        self.directors = self._people(directors)
        self.writers = self._people(writers)

    @staticmethod
    def _people(credits):
        people = defaultdict(list)
        for name in sorted(credits, key=lambda n: -credits[n]):
            # "Shin Min Ah", "Oh", "Ahn": that h is not pronounced
            compact = re.sub(r"[^a-z]", "", re.sub(r"(?<=[ao])h(?=n?\b)", "", name.lower()))
            if compact:
                people[sound_key(compact)[:1]].append((compact, name))
        return people

    def title(self, text: str, typos=True):
        """Catalog title for a name in any script, or None."""
        exact = self.by_script.get(script_key(text))
        if exact or not HANGUL.search(text):
            return exact
        key = sound_key(romanize(text))
        if len(key) < 3:
            return None
        if key in self.by_sound:
            return self.by_sound[key][0]
        if not typos:
            return None
        allowed = 0 if len(key) < 6 else 1 if len(key) < 9 else 2 if len(key) < 14 else 3
        best = None
        for name, titles in self.by_sound.items():
            if abs(len(name) - len(key)) > allowed or _digits(name) != _digits(key):
                continue
            distance = OSA.distance(key, name, score_cutoff=allowed)
            if distance <= allowed and (best is None or distance < best[0]):
                best = (distance, titles[0])
        return best[1] if best else None

    def person(self, text: str, people=None):
        """Catalog spelling of a person's Korean name, or None."""
        text = text.replace(" ", "")
        if people is None and text in STAGE_NAMES:
            return STAGE_NAMES[text]
        if not re.fullmatch(r"[가-힣]{2,4}", text):
            return None
        for surname in ("", *OTHER_SURNAMES.get(text[0], ())):
            found = self._person_spelled(romanize_name(text, surname), people or self.actors)
            if found:
                return found
        return None

    def person_in_latin(self, text: str):
        """Catalog spelling of a name typed another way: "Lee Jun" is credited as Lee Joon."""
        words = re.findall(r"[a-z]+", text.lower())
        surnames = {*SURNAMES.values(), *(s for group in OTHER_SURNAMES.values() for s in group)}
        if not 2 <= len(words) <= 3 or sound_key(words[0]) not in {sound_key(s) for s in surnames}:
            return None
        return self._person_spelled("".join(words), self.actors)

    @staticmethod
    def _person_spelled(wanted, people):
        key = sound_key(wanted)
        best = None
        for compact, name in people.get(key[:1], ()):
            if sound_key(compact) != key:
                continue
            # 서현 / 수현 sound the same in many romanizations; the spelling tells them apart.
            spelling = OSA.distance(wanted, compact)
            if spelling <= 4 and (best is None or spelling < best[0]):
                best = (spelling, name)
        return best[1] if best else None

    def _person_in_phrase(self, text):
        # Short names are also words (비 rain, 친구 friend): those only count on their own.
        return self.person(text) if len(text.replace(" ", "")) > 2 else None

    def _title_in_phrase(self, text):
        # A short word inside a sentence (연인 lovers) is rarely the drama of that name.
        return self.title(text, typos=False) if len(text.replace(" ", "")) > 3 else None

    def _phrase(self, text: str):
        """English for a run of words, or None when nothing in it is known."""
        words = text.split()
        if not words:
            return ""
        out, known, i = [], False, 0
        while i < len(words):
            for size in range(len(words) - i, 0, -1):
                chunk = " ".join(words[i : i + size])
                found = self._name(chunk, words[i + size] if i + size < len(words) else "")
                if found is not None:
                    out.append(found)
                    known = True
                    i += size
                    break
            else:
                out.append(words[i])
                i += 1
        return " ".join(word for word in out if word) if known else None

    def _name(self, chunk, following):
        if not HANGUL.search(chunk):
            return None
        bare = re.sub(PARTICLES, "", chunk) if len(chunk) > 2 else chunk
        for form in (chunk, bare):
            word = WORDS.get(form.replace(" ", ""))
            if word is not None:
                return word
        year = re.fullmatch(r"(\d{4})년(?:도|의)?", chunk)
        if year:
            return year.group(1)
        if following.startswith("감독"):
            director = self.person(chunk, self.directors)
            if director:
                return director
        if following.startswith("작가"):
            writer = self.person(chunk, self.writers)
            if writer:
                return writer
        found = next(
            (found for form in (chunk, bare) for found in (self._person_in_phrase(form), self._title_in_phrase(form)) if found), None
        )
        # "김은숙 드라마": nobody in a cast has the name
        return found or (self.person(chunk, self.writers) if len(chunk) == 3 and self.writers else None)

    def translate(self, query: str):
        """The search in English, or None when it isn't Korean or nothing in it is known."""
        query = " ".join(query.split()).strip(" .!?")
        if query.isascii():
            return None
        if not HANGUL.search(query):
            return self.title(query)
        bare = " ".join(w for w in query.split() if WORDS.get(w) not in ("", "drama")) or query
        if WORDS.get(bare.replace(" ", "")) is None:
            title = self.by_script.get(script_key(query)) or self.by_script.get(script_key(bare))
            found = title or self.person(bare)
            # Only search words ("tvN 로맨스", "사랑 이야기") are a topic, not a title.
            if not found and any(HANGUL.search(w) and w not in WORDS for w in bare.split()):
                found = self.title(query) or self.title(bare)
            if found:
                return found
        like = LIKE.match(query)
        if like:
            title = self.title(like.group(1))
            if title:
                rest = [w for w in (like.group(2) or "").split() if WORDS.get(w) not in ("", "drama")]
                twist = self._phrase(" ".join(rest))
                return f"like {title} but {twist}" if twist else f"like {title}"
        excluded = []
        for words, meaning in NOT_SAD.items():
            if words in query:
                excluded.append(meaning)
                query = query.replace(words, " ")
        for match in WITHOUT.finditer(query):
            thing = self._phrase(match.group(1))
            if thing:
                excluded.append(f"without {thing}")
                query = query.replace(match.group(0), " ")
        wanted = self._phrase(query)
        if excluded:
            return " ".join([wanted if wanted is not None else query.strip(), *excluded]).strip()
        return wanted
