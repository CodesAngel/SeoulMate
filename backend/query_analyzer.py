"""
Query Analyzer for SeoulMate v4.0
==================================
Phase 1 Enhancement: Query Intent Detection, Dynamic Weights, and Query Expansion

Features:
1. Intent Detection - Understand what user is looking for
2. Entity Extraction - Extract actors, genres, years, etc.
3. Query Expansion - Add synonyms and related terms
4. Dynamic Weight Calculation - Adjust semantic/lexical balance
"""

import re
from typing import Dict, List, Tuple, Optional
from datetime import datetime
from enum import Enum


class QueryIntent(Enum):
    """Different types of user intents"""

    SIMILAR_TO = "similar_to"  # "like Goblin", "similar to..."
    GENRE_BROWSE = "genre_browse"  # "romance drama", "action series"
    ACTOR_BASED = "actor_based"  # "Park Seo-joon drama"
    TOP_RATED = "top_rated"  # "best drama", "top rated"
    YEAR_BASED = "year_based"  # "2023 drama", "recent shows"
    EMOTION_BASED = "emotion_based"  # "sad drama", "feel-good"
    CONSTRAINT_BASED = "constraint"  # "short drama", "under 10 episodes"
    TRENDING = "trending"  # "popular now", "trending"
    VAGUE = "vague"  # "good drama", "something nice"
    SPECIFIC_TITLE = "specific_title"  # Direct title search


# Synonym dictionary for query expansion
SYNONYMS = {
    # Emotions
    "funny": ["comedy", "humorous", "lighthearted", "hilarious", "witty"],
    "sad": ["melodrama", "tearjerker", "emotional", "tragic", "touching"],
    "scary": ["horror", "thriller", "suspense", "creepy", "dark"],
    "happy": ["uplifting", "cheerful", "feel-good", "heartwarming", "joyful"],
    "romantic": ["romance", "love story", "romantic", "sweet"],
    "exciting": ["action", "thrilling", "intense", "fast-paced"],
    # Time-related
    "old": ["classic", "vintage", "retro", "90s", "2000s"],
    "new": ["recent", "latest", "modern", "current", "2023", "2024", "2025"],
    "recent": ["new", "latest", "modern", "current"],
    # Quality
    "best": ["top rated", "highly rated", "excellent", "masterpiece"],
    "good": ["great", "quality", "recommended", "popular"],
    "popular": ["trending", "famous", "well-known", "hit"],
    # Length
    "short": ["mini series", "few episodes", "quick", "brief"],
    "long": ["extended", "many episodes", "long-running"],
    # K-Drama Specific Genres
    "historical": ["period", "costume", "sageuk", "dynasty", "joseon"],
    "fantasy": ["supernatural", "magical", "paranormal", "mystical"],
    "mystery": ["detective", "crime", "whodunit", "investigation"],
    "family": ["wholesome", "heartwarming", "slice of life", "warm"],
    "office": ["workplace", "career", "business", "corporate"],
    "workplace": ["office", "career", "corporate"],
    "school": ["youth", "high school", "college", "campus", "student"],
    "medical": ["doctor", "hospital", "healthcare", "surgeon"],
    "law": ["legal", "lawyer", "attorney", "court", "justice"],
    "revenge": ["vengeance", "payback", "retribution", "grudge"],
    "cooking": ["culinary", "chef", "food", "restaurant"],
    "sports": ["athletic", "competition", "team", "game"],
    "music": ["musical", "band", "singer", "idol", "k-pop"],
    "zombie": ["apocalypse", "survival", "undead", "post-apocalyptic"],
    # Common K-Drama themes
    "time travel": ["time slip", "time loop", "temporal"],
    "reincarnation": ["rebirth", "past life", "second chance"],
    "chaebol": ["rich", "wealthy", "heir", "billionaire", "elite"],
}


# Intent detection patterns
INTENT_PATTERNS = {
    QueryIntent.SIMILAR_TO: [
        # "i'd like romance" / "i would like ..." / "i like ..." state a wish, not "dramas like X".
        r"(?<!i'd )(?<!i )(?<!would )(?<!really )\b(like|similar to|same as|reminds me of|something like)\s+(.+)",
        r"(?<!i'd )(?<!i )(?<!would )(?<!really )\b(similar|like)\s+",
        r"more\s+(of|like)",
        r"anything\s+like",
        r"shows?\s+like",
    ],
    QueryIntent.ACTOR_BASED: [
        r"(with|starring|featuring|by|acted by|cast)\s+([A-Z][a-z]+(\s+[A-Z][a-z]+)+)",
        r"([A-Z][a-z]+(\s+[A-Z][a-z]+)+)\s+(drama|series|show|kdrama|k-drama)",
        r"(actor|actress|lead|main cast).*([A-Z][a-z]+)",
    ],
    QueryIntent.TOP_RATED: [
        r"\b(best|top rated|highly rated|excellent|masterpiece|must watch|critically acclaimed)\b",
        r"(top|best)\s+\d+",
        r"(highest|most)\s+rated",
        r"award[- ]winning",
        r"(highly|most)\s+(recommended|popular|acclaimed)",
    ],
    QueryIntent.YEAR_BASED: [
        r"\b(20\d{2}|19\d{2})s?\b",  # Match years and decades ("1990s")
        r"\b(recent|new|latest|current|modern|fresh|ongoing)\b",
        r"from\s+(20\d{2})",
        r"(this|last)\s+(year|season)",
        r"20\d{2}.*drama",
    ],
    QueryIntent.EMOTION_BASED: [
        r"\b(sad|funny|scary|happy|romantic|exciting|emotional|touching|heartwarming|hilarious|dark|intense)",
        r"\b(cry|laugh|smile|scared|romance|suspense|thrill)",
        r"(feel good|tearjerker|lighthearted|feel-good|uplifting|heartbreaking)",
        r"(mood|feeling|vibe).*(?:sad|happy|romantic|exciting|dark)",
        r"(romcom|rom-com|romantic comedy)",
    ],
    QueryIntent.CONSTRAINT_BASED: [
        r"(short|long|quick|under|less than|more than|around|approximately)\s+\d*\s*(episode|ep|episodes)",
        r"(mini series|limited series|long series)",
        r"\d+\s*(episode|ep)",
        r"(binge|binge-watch|marathon)",
    ],
    QueryIntent.TRENDING: [
        r"\b(trending|popular now|what's hot|viral|buzz|currently popular|most watched)\b",
        r"(everyone\s+watching|currently\s+watching|people\s+watching)",
        r"(right now|at the moment|these days)",
        r"\b(hot|fire|blowing up)\b",
    ],
    QueryIntent.VAGUE: [
        r"^(good|nice|great|something|any|recommend|suggest)(\s+(drama|kdrama|k-drama|show))?$",
        r"^(what\s+should\s+i\s+watch|suggest|recommend|anything|any\s+drama)$",
        r"^(recommend|suggest)\s+me\s+(something|anything|a)?\s*(good|nice|great|worth watching)?",
        r"^(i\s+want\s+to\s+watch|show\s+me|give\s+me)\s+(something|anything|a)?\s*(good|nice|great)?",
        r"^(drama|kdrama|k-drama|show)$",
    ],
}


# Known K-drama actors with common romanization variants. Also used by app.py to
# match cast lists, where MyDramaList credits can use a variant ('Park Seo Jun').
ACTOR_ALIASES = {
    "Hyun Bin": ["hyun bin"],
    "Park Seo Joon": ["park seo joon", "park seo-joon", "park seo jun"],
    "Song Joong Ki": ["song joong ki", "song joong-ki"],
    "Lee Min Ho": ["lee min ho", "lee min-ho"],
    "Kim Soo Hyun": ["kim soo hyun", "kim soo-hyun", "kim su hyun"],
    "Ji Chang Wook": ["ji chang wook", "ji chang-wook"],
    "Gong Yoo": ["gong yoo"],
    "IU": ["iu", "lee ji eun", "lee ji-eun"],
    # Stage names the catalog credits under the full name (issue #4, item 4)
    "Doh Kyung Soo": ["doh kyung soo", "do kyung soo", "d.o"],
    "Ro Woon": ["ro woon", "rowoon"],
    "Seo Hyun": ["seo hyun", "seohyun"],
    "Lim Yoon A": ["lim yoon a", "im yoon ah", "yoona"],
    "Lee Jong Suk": ["lee jong suk", "lee jong-suk"],
    "Park Bo Gum": ["park bo gum", "park bo-gum"],
    "Nam Joo Hyuk": ["nam joo hyuk", "nam joo-hyuk"],
    "Lee Dong Wook": ["lee dong wook", "lee dong-wook"],
    "Kim Woo Bin": ["kim woo bin", "kim woo-bin"],
    "Park Hyung Sik": ["park hyung sik", "park hyung-sik"],
    "Yoo Seung Ho": ["yoo seung ho", "yoo seung-ho"],
    "Song Hye Kyo": ["song hye kyo", "song hye-kyo"],
    "Jun Ji Hyun": ["jun ji hyun", "jeon ji hyun", "jun ji-hyun"],
    "Park Shin Hye": ["park shin hye", "park shin-hye"],
    "Bae Suzy": ["suzy", "bae suzy", "bae su ji", "bae soo ji"],
    "Han Ji Min": ["han ji min", "han ji-min"],
    "Son Ye Jin": ["son ye jin", "son ye-jin"],
    "Kim Ji Won": ["kim ji won", "kim ji-won"],
    "Park Min Young": ["park min young", "park min-young"],
    "Seo Ye Ji": ["seo ye ji", "seo yea ji", "seo ye-ji"],
    "Kim Go Eun": ["kim go eun", "kim go-eun"],
    # Romanization variants credited on different dramas (issue #4, item 2). Only
    # pairs that are the same Korean name; look-alike names of different actors
    # (Lee Da Hae / Lee Da Hee, Park Ji Yeon / Park Ji Yoon...) are NOT merged.
    "Lee Jun Hyuk": ["lee jun hyuk", "lee joon hyuk", "lee joon-hyuk"],
    "Sung Joon": ["sung joon", "sung jun"],
    "Jung Yoo Mi": ["jung yoo mi", "jung yu mi", "jung yu-mi"],
    "Gong Myung": ["gong myung", "gong myoung"],
    "Lee Hee Joon": ["lee hee joon", "lee hee jun"],
    "Lee Sung Kyung": ["lee sung kyung", "lee sung kyoung", "lee sung-kyung"],
    "Lee Joo Young": ["lee joo young", "lee ju young"],
    "Park Ju Hyun": ["park ju hyun", "park joo hyun"],
    "Kim Yoo Ri": ["kim yoo ri", "kim yu ri"],
    "Lee Yoo Ri": ["lee yoo ri", "lee yu ri"],
    "Ha Joon": ["ha joon", "ha jun"],
    "Kim Mu Yeol": ["kim mu yeol", "kim moo yul"],
    "Kim Hye Jun": ["kim hye jun", "kim hye joon"],
    "Jung Su Bin": ["jung su bin", "chung su bin"],
    "Moon Jung Hee": ["moon jung hee", "moon jeong hee"],
    "Lee Seung Joon": ["lee seung joon", "lee seung jun"],
    "Choi Moo Sung": ["choi moo sung", "choi mu sung"],
    "Park Jung Woo": ["park jung woo", "park jeong woo"],
    "Yoo Sun Ho": ["yoo sun ho", "yoo seon ho"],
    "Choi Deok Moon": ["choi deok moon", "choi duk moon"],
    "Park Geun Hyung": ["park geun hyung", "park gun hyung"],
    "Jin Seon Kyu": ["jin seon kyu", "jin sun kyu"],
    "Yoon Yoo Sun": ["yoon yoo sun", "yun yu sun"],
    "Jo Yoon Hee": ["jo yoon hee", "jo yun hee"],
    "Lee Yeol Eum": ["lee yeol eum", "lee yul eum"],
}

# Words around a one-word stage name that leave it the subject: "Rain dramas", "actor Rain"
STAGE_NAME_CUES = {"actor", "actress", "singer", "idol", "starring"}
STAGE_NAME_FILLER = STAGE_NAME_CUES | {
    "a", "all", "best", "by", "drama", "dramas", "in", "kdrama", "kdramas", "k-drama", "k-dramas",
    "korean", "series", "show", "shows", "the", "with",
}
STAGE_NAME_MIN_CREDITS = 3


class QueryAnalyzer:
    """Analyzes user queries to extract intent, entities, and expand terms"""

    def __init__(self):
        self.synonyms = SYNONYMS
        self.intent_patterns = INTENT_PATTERNS
        self.known_actors = {}
        self.stage_names = {}

    def set_known_actors(self, names):
        """Register catalog cast names (2+ words) so any credited actor is detected."""
        for name in names:
            name = " ".join(str(name).split())
            key = " ".join(re.findall(r"[a-z0-9]+", name.lower()))
            if len(key.split()) >= 2:
                self.known_actors.setdefault(key, name)

    def set_stage_names(self, credits, titles):
        """Register one-word cast names ("Rain") with their number of dramas. A name
        that is also a drama's title or nickname stays a title search."""
        titles = {title.lower() for title in titles}
        self.stage_names = {
            name.lower(): (name, count)
            for name, count in credits.items()
            if len(name.split()) == 1 and name.lower() not in titles
        }

    def _stage_name(self, query: str) -> Optional[str]:
        """The one-word actor the whole query is about. These names are also everyday
        words, so "love in the rain" is not about Rain, and a little-credited name
        needs a cue ("actor Key")."""
        words = query.split()
        names = [word for word in words if word not in STAGE_NAME_FILLER]
        if len(names) != 1:
            return None
        name, count = self.stage_names.get(names[0], (None, 0))
        cued = bool(STAGE_NAME_CUES & set(words))
        return name if count >= STAGE_NAME_MIN_CREDITS or (count and cued) else None

    def analyze(self, query: str) -> Dict:
        """
        Main analysis function

        Returns:
            {
                'original_query': str,
                'intent': QueryIntent,
                'expanded_query': str,
                'entities': dict,
                'dynamic_alpha': float,
                'confidence': float
            }
        """
        query_lower = query.lower().strip()

        # Detect intent
        intent, confidence = self._detect_intent(query_lower)

        # Extract entities
        entities = self._extract_entities(query_lower)
        if entities.get("actors"):
            intent, confidence = QueryIntent.ACTOR_BASED, 0.9

        # Expand query with synonyms
        expanded_query = self._expand_query(query_lower)

        # Calculate dynamic alpha (semantic vs lexical weight)
        dynamic_alpha = self._calculate_dynamic_alpha(intent, entities)

        return {
            "original_query": query,
            "intent": intent,
            "expanded_query": expanded_query,
            "entities": entities,
            "dynamic_alpha": dynamic_alpha,
            "confidence": confidence,
            "timestamp": datetime.utcnow().isoformat(),
        }

    def _detect_intent(self, query: str) -> Tuple[QueryIntent, float]:
        """
        Detect user intent from query

        Returns:
            (intent, confidence_score)
        """
        # Check each intent pattern
        for intent, patterns in self.intent_patterns.items():
            if intent == QueryIntent.ACTOR_BASED:
                continue
            for pattern in patterns:
                if re.search(pattern, query, re.IGNORECASE):
                    return intent, 0.9  # High confidence on pattern match

        # Check for specific title (capitalized words)
        if re.search(r"[A-Z][a-z]+(\s+[A-Z][a-z]+)+", query):
            return QueryIntent.SPECIFIC_TITLE, 0.8

        # Default to genre browse if contains common genres
        common_genres = [
            "romance",
            "romantic",
            "action",
            "comedy",
            "thriller",
            "historical",
            "fantasy",
            "horror",
            "drama",
            "crime",
            "mystery",
            "medical",
            "law",
            "legal",
            "school",
            "office",
            "workplace",
            "family",
            "sports",
            "music",
            "cooking",
            "revenge",
            "zombie",
            "sageuk",
        ]
        if any(genre in query.lower() for genre in common_genres):
            return QueryIntent.GENRE_BROWSE, 0.7

        # Fallback to vague
        return QueryIntent.VAGUE, 0.5

    def _extract_entities(self, query: str) -> Dict:
        """
        Extract entities like actors, years, genres, etc.

        Returns:
            {
                'actors': List[str],
                'genres': List[str],
                'years': List[int],
                'emotions': List[str],
                'constraints': Dict
            }
        """
        entities = {
            "actors": [],
            "genres": [],
            "exclude_genres": [],
            "themes": [],
            "exclude_themes": [],
            "years": [],
            "emotions": [],
            "exclude_emotions": [],
            "constraints": {},
        }

        # Extract actors (capitalized names) - Enhanced detection
        actor_aliases = ACTOR_ALIASES

        # Check for known actors first (case-insensitive, whole words: "iu" must
        # not fire inside "stadium")
        query_lower = query.lower()
        detected_actors = []
        for canonical_actor, aliases in actor_aliases.items():
            if any(
                re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", query_lower)
                for alias in aliases
            ):
                detected_actors.append(canonical_actor)

        # Then any credited cast name from the catalog (the query reaching here is
        # already lowercased, so the capitalized-name pattern below rarely fires)
        words = re.findall(r"[a-z0-9]+", query_lower)
        detected_aliases = {
            " ".join(re.findall(r"[a-z0-9]+", alias))
            for actor in detected_actors
            for alias in actor_aliases.get(actor, [])
        }
        for size in (4, 3, 2):
            for start in range(len(words) - size + 1):
                key = " ".join(words[start : start + size])
                name = self.known_actors.get(key)
                # A name inside an alias already detected ("lee joon" in "lee joon
                # hyuk") is not a second actor.
                if name and key not in detected_aliases and not any(
                    f" {key} " in f" {alias} " for alias in detected_aliases
                ) and not any(
                    name.lower() in actor.lower() or actor.lower() in name.lower()
                    for actor in detected_actors
                ):
                    detected_actors.append(name)

        stage_name = None if detected_actors else self._stage_name(query_lower)
        if stage_name:
            detected_actors.append(stage_name)

        # Then use pattern matching for other actors
        actor_pattern = r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b"
        potential_actors = re.findall(actor_pattern, query)

        # Filter out common non-actor phrases
        non_actor_words = {
            "Good Doctor",
            "The King",
            "My Love",
            "True Beauty",
            "Strong Woman",
            "What Wrong",
            "Hospital Playlist",
            "Crash Landing",
            "Business Proposal",
            "Secret Garden",
            "Boys Over",
            "Moon Lovers",
            "Goblin Dokkaebi",
        }
        detected_actors.extend(
            [
                actor
                for actor in potential_actors
                if actor not in non_actor_words
                and len(actor.split()) >= 2
                and actor.lower() not in [a.lower() for a in detected_actors]
            ]
        )

        entities["actors"] = detected_actors

        # Extract years
        year_pattern = r"\b(19\d{2}|20[0-2]\d)\b"
        entities["years"] = [int(y) for y in re.findall(year_pattern, query)]

        # Extract genres (matching actual dataset genres)
        # Map query terms to actual dataset genre names
        genre_mapping = {
            # Romance
            "romantic": "Romance",
            "romance": "Romance",
            "love": "Romance",
            "romcom": "Romance",
            "rom-com": "Romance",
            "romantic comedy": "Romance",
            # Comedy
            "comedy": "Comedy",
            "funny": "Comedy",
            "hilarious": "Comedy",
            "humor": "Comedy",
            "humorous": "Comedy",
            "lighthearted": "Comedy",
            # Action & Thriller
            "action": "Action",
            "thriller": "Thriller",
            "suspense": "Thriller",
            "intense": "Thriller",
            # Mystery & Crime
            "mystery": "Mystery",
            "detective": "Mystery",
            "whodunit": "Mystery",
            "crime": "Crime",
            "investigation": "Mystery",
            # Horror & Dark
            "horror": "Horror",
            "scary": "Horror",
            "creepy": "Horror",
            "dark": "Thriller",
            # Fantasy & Supernatural
            "fantasy": "Fantasy",
            "supernatural": "Supernatural",
            "paranormal": "Supernatural",
            "magical": "Fantasy",
            # Historical
            "historical": "Historical",
            "period": "Historical",
            "sageuk": "Historical",
            "joseon": "Historical",
            "dynasty": "Historical",
            "costume": "Historical",
            # Drama & Melodrama
            "melodrama": "Melodrama",
            "sad": "Melodrama",
            "emotional": "Melodrama",
            "tearjerker": "Melodrama",
            "touching": "Melodrama",
            "drama": "Drama",
            # Family & Life
            "family": "Family",
            "wholesome": "Family",
            "heartwarming": "Family",
            "slice of life": "Life",
            "life": "Life",
            # Youth & School
            "youth": "Youth",
            "school": "Youth",
            "teen": "Youth",
            "high school": "Youth",
            "college": "Youth",
            "campus": "Youth",
            "student": "Youth",
            # Medical
            "medical": "Medical",
            "hospital": "Medical",
            "doctor": "Medical",
            "healthcare": "Medical",
            "surgeon": "Medical",
            "surgery": "Medical",
            # Law & Legal
            "law": "Law",
            "legal": "Law",
            "lawyer": "Law",
            "attorney": "Law",
            "court": "Law",
            "justice": "Law",
            # Business & Office
            "business": "Business",
            "office": "Business",
            "workplace": "Business",
            "corporate": "Business",
            "career": "Business",
            # Others
            "sports": "Sports",
            "music": "Music",
            "musical": "Music",
            "food": "Food",
            "cooking": "Food",
            "culinary": "Food",
            "restaurant": "Food",
            "adventure": "Adventure",
            "sci-fi": "Sci-Fi",
            "scifi": "Sci-Fi",
            "science fiction": "Sci-Fi",
            "psychological": "Psychological",
            "political": "Political",
            "revenge": "Revenge",
            "vengeance": "Revenge",
            "zombie": "Thriller, Horror",
            "zombies": "Thriller, Horror",
            "apocalypse": "Thriller, Horror",
        }

        query_lower = query.lower()
        detected_genres = []
        excluded_genres = []

        exclusion_query = ""
        # The excluded part ends at the end of its clause: in "not too dark, but
        # funny" only "too dark" is excluded, and "funny" is still wanted.
        exclusion_match = re.search(
            r"\b(?:not|without|except|exclude|no)\b\s+(?!(?:more|less|fewer|longer|later|earlier)\b)(.+?)(?=\s*(?:[,.;!?]|\bbut\b|$))",
            query_lower,
        )
        if exclusion_match:
            exclusion_query = exclusion_match.group(1)

        def has_term(text: str, term: str) -> bool:
            # Whole words only ("law" is not in "flawless", "life" not in
            # "afterlife"); common endings still count ("lawyers", "lovers", "darker", "musicians").
            return re.search(rf"\b{re.escape(term)}(?:s|es|r|rs|er|ers|ian|ians)?\b", text) is not None

        # Sort by length (longest first) to match multi-word terms first
        sorted_terms = sorted(genre_mapping.keys(), key=len, reverse=True)

        for term in sorted_terms:
            excluded_term = bool(exclusion_query) and has_term(exclusion_query, term)
            if has_term(query_lower, term) and not excluded_term:
                genre = genre_mapping[term]
                # Handle comma-separated genres (e.g., "Romance, Comedy")
                if "," in genre:
                    detected_genres.extend([g.strip() for g in genre.split(",")])
                else:
                    detected_genres.append(genre)
            if excluded_term:
                genre = genre_mapping[term]
                if "," in genre:
                    excluded_parts = [g.strip() for g in genre.split(",")]
                    if term in {"zombie", "zombies", "apocalypse"}:
                        excluded_parts = [
                            g for g in excluded_parts if g.lower() != "thriller"
                        ]
                    excluded_genres.extend(excluded_parts)
                else:
                    excluded_genres.append(genre)

        entities["exclude_genres"] = list(set(excluded_genres))
        entities["genres"] = [
            genre for genre in list(set(detected_genres)) if genre not in entities["exclude_genres"]
        ]

        # Extract themes (common K-drama themes)
        theme_keywords = {
            "time travel": ["time travel", "time slip", "time loop"],
            "north korea": ["north korea", "north korean", "defector"],
            "food": ["restaurant", "food", "cooking", "chef"],
            "contract marriage": ["contract marriage", "fake marriage", "marriage contract"],
            "rich ceo romance": ["rich ceo", "ceo romance", "chaebol romance", "rich boss"],
            "school bullying": [
                "school bullying",
                "bullying",
                "bullied",
                "school violence",
                "bully revenge",
                "bullying revenge",
            ],
            "legal corruption": ["law firm corruption", "legal corruption", "corrupt lawyer", "corrupt prosecutor"],
            "supernatural hotel": ["ghost supernatural hotel", "ghost hotel", "supernatural hotel", "haunted hotel"],
            "survival game": ["survival game", "death game", "deadly game"],
            "startup workplace": ["workplace startup", "startup", "start-up", "office startup"],
            "healing slice of life": ["healing slice of life", "healing drama", "slice of life", "comfort drama"],
            "revenge": ["revenge", "vengeance"],
            "medical": ["doctor", "hospital", "medical"],
            "law": ["lawyer", "attorney", "law", "court"],
        }

        detected_themes = []
        excluded_themes = []
        for theme, keywords in theme_keywords.items():
            if any(kw in query_lower for kw in keywords):
                detected_themes.append(theme)
            if exclusion_query and any(kw in exclusion_query for kw in keywords):
                excluded_themes.append(theme)

        entities["exclude_themes"] = list(set(excluded_themes))
        entities["themes"] = [
            theme for theme in detected_themes if theme not in entities["exclude_themes"]
        ]

        # Extract emotions
        emotions = [
            "sad",
            "funny",
            "scary",
            "happy",
            "romantic",
            "exciting",
            "emotional",
            "touching",
            "heartwarming",
            "dark",
            "intense",
        ]
        excluded_emotions = [e for e in emotions if exclusion_query and e in exclusion_query]
        entities["exclude_emotions"] = list(set(excluded_emotions))
        entities["emotions"] = [
            e
            for e in emotions
            if e in query.lower() and e not in entities["exclude_emotions"]
        ]

        # Extract constraints (episode count, duration)
        episode_match = re.search(
            r"(under|less than|fewer than)\s+(\d+)\s+episode", query
        )
        if episode_match:
            entities["constraints"]["max_episodes"] = int(episode_match.group(2))

        episode_match = re.search(r"(more than|over)\s+(\d+)\s+episode", query)
        if episode_match:
            entities["constraints"]["min_episodes"] = int(episode_match.group(2))

        return entities

    def _expand_query(self, query: str) -> str:
        """
        Expand query with synonyms and related terms

        Example:
            "funny drama" -> "funny comedy humorous lighthearted drama"
        """
        words = query.split()
        expanded_words = []

        for word in words:
            expanded_words.append(word)

            # Add synonyms if available
            if word in self.synonyms:
                # Add top 2 synonyms to avoid too much expansion
                expanded_words.extend(self.synonyms[word][:2])

        return " ".join(expanded_words)

    def _calculate_dynamic_alpha(self, intent: QueryIntent, entities: Dict) -> float:
        """
        Calculate dynamic alpha (semantic vs lexical weight)

        Alpha ranges from 0.0 (all lexical) to 1.0 (all semantic)
        Default is 0.7 (70% semantic, 30% lexical)

        Strategy:
        - Specific searches (titles, actors) -> More lexical (lower alpha)
        - Vague/emotional searches -> More semantic (higher alpha)
        """
        # Intent-based weights
        intent_weights = {
            QueryIntent.SPECIFIC_TITLE: 0.3,  # Very lexical
            QueryIntent.ACTOR_BASED: 0.35,  # Mostly lexical
            QueryIntent.YEAR_BASED: 0.5,  # Balanced
            QueryIntent.GENRE_BROWSE: 0.65,  # Slightly semantic
            QueryIntent.TOP_RATED: 0.6,  # Balanced-semantic
            QueryIntent.EMOTION_BASED: 0.85,  # Very semantic
            QueryIntent.SIMILAR_TO: 0.75,  # Semantic
            QueryIntent.TRENDING: 0.55,  # Balanced
            QueryIntent.CONSTRAINT_BASED: 0.6,  # Balanced-semantic
            QueryIntent.VAGUE: 0.8,  # Very semantic
        }

        base_alpha = intent_weights.get(intent, 0.7)

        # Adjust based on entities
        if entities["actors"]:
            base_alpha -= 0.1  # More lexical if actor mentioned

        if entities["years"]:
            base_alpha -= 0.05  # Slightly more lexical

        if entities["emotions"]:
            base_alpha += 0.1  # More semantic for emotions

        # Clamp to valid range
        return max(0.2, min(0.95, base_alpha))


# Utility functions
def get_search_strategy(intent: QueryIntent) -> Dict:
    """
    Get recommended search strategy for each intent

    Returns:
        {
            'use_reranker': bool,
            'top_k_candidates': int,
            'apply_diversity': bool,
            'boost_popularity': float
        }
    """
    strategies = {
        QueryIntent.SPECIFIC_TITLE: {
            "use_reranker": False,  # Exact match is enough
            "top_k_candidates": 20,
            "apply_diversity": False,
            "boost_popularity": 0.0,
        },
        QueryIntent.ACTOR_BASED: {
            "use_reranker": True,
            "top_k_candidates": 50,
            "apply_diversity": True,
            "boost_popularity": 0.1,
        },
        QueryIntent.TOP_RATED: {
            "use_reranker": True,
            "top_k_candidates": 100,
            "apply_diversity": True,
            "boost_popularity": 0.2,
        },
        QueryIntent.EMOTION_BASED: {
            "use_reranker": True,
            "top_k_candidates": 80,
            "apply_diversity": True,
            "boost_popularity": 0.05,
        },
        QueryIntent.VAGUE: {
            "use_reranker": True,
            "top_k_candidates": 100,
            "apply_diversity": True,
            "boost_popularity": 0.3,  # Boost popular items
        },
        QueryIntent.TRENDING: {
            "use_reranker": False,
            "top_k_candidates": 50,
            "apply_diversity": True,
            "boost_popularity": 0.5,  # Heavy popularity boost
        },
    }

    # Default strategy
    default = {
        "use_reranker": True,
        "top_k_candidates": 50,
        "apply_diversity": True,
        "boost_popularity": 0.1,
    }

    return strategies.get(intent, default)


# Example usage and testing
if __name__ == "__main__":
    analyzer = QueryAnalyzer()

    # Test cases
    test_queries = [
        "romantic comedy drama",
        "something like Goblin",
        "Park Seo-joon drama",
        "best 2023 drama",
        "sad emotional drama",
        "short drama under 10 episodes",
        "trending drama",
        "good drama",
        "Crash Landing on You",
    ]

    print("=" * 80)
    print("QUERY ANALYZER TEST")
    print("=" * 80)

    for query in test_queries:
        print(f"\n📝 Query: '{query}'")
        result = analyzer.analyze(query)
        print(
            f"   Intent: {result['intent'].value} (confidence: {result['confidence']})"
        )
        print(f"   Dynamic Alpha: {result['dynamic_alpha']:.2f}")
        print(f"   Expanded: '{result['expanded_query']}'")
        if result["entities"]["actors"]:
            print(f"   Actors: {result['entities']['actors']}")
        if result["entities"]["genres"]:
            print(f"   Genres: {result['entities']['genres']}")
        if result["entities"]["emotions"]:
            print(f"   Emotions: {result['entities']['emotions']}")

        strategy = get_search_strategy(result["intent"])
        print(
            f"   Strategy: Reranker={strategy['use_reranker']}, "
            f"Diversity={strategy['apply_diversity']}, "
            f"Pop Boost={strategy['boost_popularity']}"
        )
