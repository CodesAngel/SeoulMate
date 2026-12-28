"""Actors like another actor: the same kinds of drama in the same years. No models or database."""

import math
from collections import Counter, defaultdict
from functools import lru_cache

MIN_CREDITS = 2  # to say anything about an actor
MIN_LEADS = 3  # to be suggested
SUPPORTING = 0.35  # weight of a role billed third or later
ERA_YEARS = 6.0  # how far apart two careers may be before it counts


class SimilarActors:
    def __init__(self, credits, features, watchers, year):
        """`credits`: (actor, drama, billing position from 0); `features(drama)`: its genres
        and tags; `watchers(drama)`; `year(drama)` or None."""
        self.roles = defaultdict(dict)  # actor -> drama title -> (drama, weight)
        leads = Counter()
        for actor, drama, position in credits:
            weight = (1.0 if position < 2 else SUPPORTING) * math.log1p(watchers(drama))
            self.roles[actor][drama["Title"]] = (drama, weight)
            leads[actor] += position < 2
        dramas = {title: drama for roles in self.roles.values() for title, (drama, _) in roles.items()}
        self.features = {title: set(features(drama)) for title, drama in dramas.items()}
        self.years = {title: year(drama) for title, drama in dramas.items()}
        counts = Counter(feature for found in self.features.values() for feature in found)
        self.rarity = {feature: math.log(len(dramas) / n) for feature, n in counts.items()}
        self.fame = {
            actor: math.log1p(sum(watchers(d) * (w > 0) for d, w in roles.values())) for actor, roles in self.roles.items()
        }
        self.known_for = {
            actor: max(roles.values(), key=lambda role: role[1] * 1000 + watchers(role[0]) / 1e6)[0]
            for actor, roles in self.roles.items()
        }
        self.candidates = [actor for actor, count in leads.items() if count >= MIN_LEADS]
        self.top_fame = max(self.fame.values(), default=1.0)
        self.similar = lru_cache(maxsize=2048)(self._similar)

    def _profile(self, actor, without=frozenset()):
        """(feature -> weight, mean year) of the actor's roles."""
        profile, years, total = defaultdict(float), 0.0, 0.0
        for title, (_, weight) in self.roles[actor].items():
            if title in without:
                continue
            for feature in self.features[title]:
                profile[feature] += weight * self.rarity[feature]
            if self.years[title]:
                years += weight * self.years[title]
                total += weight
        return profile, years / total if total else None

    @staticmethod
    def _cosine(a, b):
        dot = sum(value * b[feature] for feature, value in a.items() if feature in b)
        size = math.sqrt(sum(v * v for v in a.values()) * sum(v * v for v in b.values()))
        return dot / size if size else 0.0

    def _similar(self, actor, limit=24):
        """[(actor, their best-known drama)], most alike first."""
        if len(self.roles.get(actor, ())) < MIN_CREDITS:
            return ()
        scored = []
        for other in self.candidates:
            if other == actor:
                continue
            # Co-stars share whole dramas; what they do apart says if they are alike.
            shared = frozenset(self.roles[actor].keys() & self.roles[other].keys())
            mine, my_year = self._profile(actor, shared)
            theirs, their_year = self._profile(other, shared)
            score = self._cosine(mine, theirs)
            if my_year and their_year:
                score *= math.exp(-abs(my_year - their_year) / ERA_YEARS)
            scored.append((score * (0.4 + 0.6 * (self.fame[other] / self.top_fame) ** 4), other))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return tuple((other, self.known_for[other]) for score, other in scored[:limit] if score > 0)
