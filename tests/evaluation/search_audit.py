"""Fan-style searches for items 1 to 18 of issue #4 (0: the follow-ups), each checked against the catalog
data in the results (genre, year, tags, cast...).

Wider than search_regression_suite.py: other wordings of each fault, and searches that
look like one but aren't. Run it against a running API:
    SEOULMATE_API_URL=http://127.0.0.1:8001 python tests/evaluation/search_audit.py
"""

import os
import re
import sys
from datetime import date, datetime

import requests
from concurrent.futures import ThreadPoolExecutor as T

B = os.environ.get("SEOULMATE_API_URL", "http://127.0.0.1:8001") + "/recommend"
# Skips the API's limit of 60 searches a minute. Without the variable, requests leaves the header out.
HEADERS = {"X-SeoulMate-Key": os.environ.get("SEOULMATE_TRUSTED_KEY")}
YEAR = date.today().year


def yrs(d):
    return [int(y) for y in re.findall(r"\b(?:19|20)\d\d\b", str(d.get("Release Years")))]


tags = lambda d: {t.strip().lower() for t in str(d.get("keywords")).split(",")}
cast = lambda d: [c.strip() for c in str(d.get("Cast")).split(",")]
G = lambda g: ("genre " + g, lambda R, x: all(g in d["Genre"] for d in R))
NG = lambda g: ("no genre " + g, lambda R, x: all(g not in d["Genre"] for d in R))
NT = lambda t: ("no tag " + t, lambda R, x: all(t.lower() not in tags(d) for d in R))
AT = lambda *t: ("all tagged " + str(t), lambda R, x: all(tags(d) & {i.lower() for i in t} for d in R))
Y = lambda a, b: (f"aired {a}-{b}", lambda R, x: all(yrs(d) and max(yrs(d)) >= a and min(yrs(d)) <= b for d in R))
E = lambda a, b: (f"eps {a}-{b}", lambda R, x: all(a <= int(float(d.get("episodes") or 0)) <= b for d in R))
C = lambda *n: ("cast " + str(n), lambda R, x: all(set(n) & set(cast(d)) for d in R))
NW = lambda n: ("on " + n, lambda R, x: all(n.lower() in str(d["Network"]).lower() for d in R))
RT = lambda v: (f"rated>={v}", lambda R, x: all(float(d["rating_value"] or 0) >= v for d in R))
DR = lambda n: ("directed " + n, lambda R, x: all(n in d["Director"] for d in R))
WR = lambda n: ("written " + n, lambda R, x: all(n in str(d.get("screenwriters")) for d in R))
IN = lambda *t, k=5: (f"top{k} has {t}", lambda R, x: all(any(i == d["Title"] for d in R[:k]) for i in t))
ANY = lambda *t, k=5: (f"top{k} any {t}", lambda R, x: any(d["Title"] in t for d in R[:k]))
OUT = lambda *t: (f"without {t}", lambda R, x: not {d["Title"] for d in R} & set(t))
OR = lambda *kinds: (
    f"from a {kinds}",
    lambda R, x: all(any(k in f"{d['keywords']} {d['Description']}".lower() for k in kinds) for d in R),
)


def ended(d):
    try:
        return datetime.strptime(str(d.get("Release Years")).split(" - ")[-1].strip(), "%b %d, %Y").date() < date.today()
    except ValueError:
        return False


ENDED = ("all ended", lambda R, x: all(ended(d) for d in R))
RES = lambda t: (f"resolved {t}", lambda R, x: x["debug"].get("resolved_title") == t)
SIM = lambda t: (f"similar to {t}", lambda R, x: t in (x["debug"].get("similar_to"), x["debug"].get("resolved_title")))
NEAR = ("labelled closest", lambda R, x: bool(x.get("no_exact_match")))
EX = ("exact (no label)", lambda R, x: not x.get("no_exact_match"))
GOB = "Guardian: The Lonely and Great God"
CL = "Crash Landing on You"
A = [
    (1, "Song Joong Ki thriller", [NEAR, C("Song Joong Ki")]),
    (1, "IU horror", [C("IU"), G("Horror")]),
    (1, "Park Bo Young sports drama", [NEAR]),
    (1, "Hyun Bin romance", [EX, G("Romance"), C("Hyun Bin")]),
    (2, "Park Min Young and Park Seo Joon", [IN("What's Wrong with Secretary Kim", k=1)]),
    (2, "park seo jun", [IN("Itaewon Class", "What's Wrong with Secretary Kim")]),
    (2, "Jun Ji Hyun", [IN("My Love from the Star")]),
    (3, "best thriller of 2023", [Y(2023, 2023), G("Thriller")]),
    (3, "2024 romance", [Y(2024, 2024), G("Romance")]),
    (3, "completed dramas from 2025", [Y(2025, 2025)]),
    (3, "romcom from the 2000s", [Y(2000, 2009)]),
    (3, "melodrama 90s", [NEAR]),
    (3, "medical dramas released in 2020", [Y(2020, 2020)]),
    (3, "romance between 2016 and 2018", [Y(2016, 2018), G("Romance")]),
    (3, "crime shows before 2012", [Y(1950, 2011)]),
    (3, "early 2010s melodrama", [Y(2010, 2013)]),
    (3, "Reply 1988", [RES("Reply 1988")]),
    (3, "last year's best dramas", [Y(YEAR - 1, YEAR - 1)]),
    (4, "gumiho", [IN("Tale of the Nine-Tailed")]),
    (4, "nine tailed fox drama", [IN("Tale of the Nine-Tailed", "My Roommate Is a Gumiho")]),
    (4, "Rain", [C("Rain")]),
    (4, "D.O.", [C("Doh Kyung Soo")]),
    (4, "dramas rated above 9", [RT(9.01)]),
    (4, "underrated hidden gem", [RT(8)]),
    (4, "tvN dramas", [NW("tvN")]),
    (4, "BL drama", [AT("Gay Romance")]),
    (4, "upcoming dramas", [("unaired", lambda R, x: all(not yrs(d) for d in R))]),
    (4, "dramas where the male lead dies", [OUT("The King of Dramas")]),
    (4, "shows with a rating over 8.8", [RT(8.81)]),
    (4, "JTBC thriller", [NW("jTBC"), G("Thriller")]),
    (4, "what's good on disney plus", [NW("Disney+")]),
    (4, "boys love series", [AT("Gay Romance")]),
    (4, "nana", [C("Nana")]),
    (
        4,
        "drama where the hero dies at the end",
        [OUT("The King of Dramas"), ANY("Mr. Sunshine", "Youth of May", "Uncontrollably Fond", "Snowdrop", "Iris")],
    ),
    (4, "a drama nobody talks about", [OUT("The King of Dramas", "Dramaworld")]),
    (4, "something in the rain", [RES("Something in the Rain")]),
    (4, "top dramas", [OUT("The King of Dramas", "Dramaworld")]),
    (4, "best kdramas of all time", [OUT("The King of Dramas", "Dramaworld")]),
    (4, "rainy day mood drama", [OUT("Full House")]),
    (5, "romance without love triangle", [G("Romance"), NT("Love Triangle")]),
    (5, "not sad romance", [G("Romance"), NG("Melodrama")]),
    (5, "thriller with no romance", [G("Thriller"), NG("Romance")]),
    (5, "school drama without bullying", [NT("Bullying"), NT("School Bullying")]),
    (5, "I don't want anything sad, just comedy", [G("Comedy"), NG("Melodrama")]),
    (5, "romcom that isn't historical", [NG("Historical")]),
    (5, "fantasy but no time travel", [NT("Time Travel")]),
    (5, "crime drama except serial killers", [NT("Serial Killer")]),
    (5, "medical drama minus the romance", [NG("Romance")]),
    (5, "romance no historical no fantasy", [NG("Historical"), NG("Fantasy")]),
    (5, "Not Others", [RES("Not Others")]),
    (6, "사랑의 불시착", [RES(CL)]),
    (6, "도깨비", [RES(GOB)]),
    (6, "박보영", [C("Park Bo Young")]),
    (6, "미스터 션샤인", [RES("Mr. Sunshine")]),
    (6, "이민호", [C("Lee Min Ho")]),
    (6, "송혜교 드라마", [C("Song Hye Kyo")]),
    (6, "의학 드라마", [G("Medical")]),
    (6, "빈센조 같은 드라마", [SIM("Vincenzo")]),
    (6, "2022년 스릴러", [Y(2022, 2022), G("Thriller")]),
    (6, "나의 아저씨 비슷한 드라마 추천", [SIM("My Mister")]),
    (6, "이병헌", [C("Lee Byung Hun")]),
    (6, "사극 로맨스", [G("Historical")]),
    (6, "goblin 도깨비", [SIM(GOB)]),
    (7, "something like Crash Landing on You but historical", [SIM(CL), G("Historical")]),
    (7, "like My Mister but funny", [SIM("My Mister"), G("Comedy")]),
    (7, "shows similar to Signal but with romance", [SIM("Signal"), G("Romance")]),
    (
        7,
        "like Business Proposal but in a hospital",
        [
            SIM("Business Proposal"),
            (
                "medical",
                lambda R, x: (
                    sum("Medical" in d["Genre"] or any("hospital" in t or "doctor" in t for t in tags(d)) for d in R)
                    >= 6
                ),
            ),
        ],
    ),
    (7, "like Vincenzo but shorter", [SIM("Vincenzo"), E(1, 19)]),
    (
        7,
        "like Goblin but newer",
        [SIM(GOB), Y(2017, 2099), ("starts later", lambda R, x: all(min(yrs(d)) > 2016 for d in R if yrs(d)))],
    ),
    (7, "like The Glory but less violent", [SIM("The Glory")]),
    (7, "like Itaewon Class but from 2023", [SIM("Itaewon Class"), Y(2023, 2023)]),
    (7, "dramas like Thirty but Seventeen", [SIM("Thirty but Seventeen")]),
    (8, "director Shin Won Ho", [DR("Shin Won Ho")]),
    (8, "directed by Ahn Gil Ho", [DR("Ahn Gil Ho"), IN("The Glory")]),
    (8, "Lee Eung Bok director", [DR("Lee Eung Bok")]),
    (8, "dramas from the director Yoo In Shik", [DR("Yoo In Shik")]),
    (8, "kim won seok director thriller", [DR("Kim Won Suk"), G("Thriller")]),
    (
        8,
        "who directed Signal",
        [ANY("My Mister", "Misaeng: Incomplete Life", "Signal", "When Life Gives You Tangerines")],
    ),
    (8, "director of The Glory", [DR("Ahn Gil Ho")]),
    (9, "Song Kang", [C("Song Kang")]),
    (9, "Kim Soo Hyun", [C("Kim Soo Hyun"), OUT("A-Teen")]),
    (9, "Kim Go Eun", [C("Kim Go Eun")]),
    (9, "Lee Jun", [C("Lee Joon", "Lee Jun")]),
    (9, "Song Kang romance", [C("Song Kang"), G("Romance")]),
    (9, "Han So Hee", [C("Han So Hee")]),
    (10, "hotel de luna", [RES("Hotel del Luna")]),
    (10, "Reply series", [IN("Reply 1997", "Reply 1994", "Reply 1988", k=3)]),
    (10, "all the reply dramas", [IN("Reply 1997", "Reply 1994", "Reply 1988", k=4)]),
    (10, "desendants of the sun", [RES("Descendants of the Sun")]),
    (10, "itaweon class", [RES("Itaewon Class")]),
    (10, "whats wrong with secratary kim", [RES("What's Wrong with Secretary Kim")]),
    (10, "dr romantic series", [IN("Dr. Romantic", "Dr. Romantic Season 2", k=3)]),
    (10, "extrordinary atorney woo", [RES("Extraordinary Attorney Woo")]),
    (11, "short drama under 10 episodes", [E(1, 9)]),
    (11, "dramas I can binge in a weekend", [E(1, 10)]),
    (11, "12 episode romance", [E(12, 12), G("Romance")]),
    (11, "thriller with less than 8 episodes", [E(1, 7), G("Thriller")]),
    (11, "long family drama with 50+ episodes", [E(50, 999)]),
    (11, "mini series with 6 episodes", [E(6, 6)]),
    (12, "sageuk romance", [G("Historical")]),
    (12, "zombie", [OUT("Squid Game", "Signal")]),
    (12, "time travel romance", [OUT("Signal"), G("Romance")]),
    (12, "historical thriller", [G("Historical")]),
    (12, "medical romance", [OUT("Business Proposal", "What's Wrong with Secretary Kim")]),
    (12, "sports romance", [OUT("Business Proposal")]),
    (12, "action comedy", [OUT("What's Wrong with Secretary Kim")]),
    (12, "legal drama", [OUT("Squid Game", "Business Proposal")]),
    (12, "music drama", [OUT("Business Proposal", "Squid Game")]),
    (13, "female lead is a lawyer", [AT("Lawyer Female Lead", "Attorney Female Lead")]),
    (13, "male lead is a doctor", [AT("Doctor Male Lead", "Surgeon Male Lead", "Neurosurgeon Male Lead")]),
    (13, "heroine is a chef", [AT("Chef Female Lead")]),
    (13, "she is a prosecutor", [AT("Prosecutor Female Lead")]),
    (13, "woman detective drama", [AT("Detective Female Lead")]),
    (13, "the male lead is a ceo and falls for his secretary", [AT("Company President (CEO) Male Lead")]),
    (13, "lead actress plays a teacher", [AT("Teacher Female Lead")]),
    (14, "dramas with a sad ending", [OUT("Queen of Tears", "Happy Ending Romance")]),
    (14, "dramas that end sadly", [OUT("Queen of Tears", "Business Proposal")]),
    (14, "tragic ending romance", [OUT("Queen of Tears", "Business Proposal")]),
    (14, "romance with a happy ending", [OUT("Youth of May", "Uncontrollably Fond")]),
    (14, "kdrama with bad ending", [OUT("Happy Ending", "Happy Ending Romance")]),
    (15, "I just finished Goblin and I'm sad", [SIM(GOB)]),
    (15, "finished Reply 1988, what now?", [SIM("Reply 1988")]),
    (15, "what should I watch after Queen of Tears", [SIM("Queen of Tears")]),
    (15, "I really enjoyed Hospital Playlist and want something similar", [SIM("Hospital Playlist")]),
    (15, "my favorite drama is Signal", [SIM("Signal")]),
    (15, "need something to fill the Vincenzo void", [SIM("Vincenzo")]),
    (15, "I miss Crash Landing on You", [SIM(CL)]),
    (3, "this year's romance", [Y(YEAR, YEAR), G("Romance")]),
    (3, "best thrillers of the last 3 years", [Y(YEAR - 3, 2099), G("Thriller")]),
    (4, "greatest kdramas ever", [OUT("The King of Dramas", "Dramaworld"), RT(8)]),
    (4, "top 10 korean dramas", [OUT("The King of Dramas", "Dramaworld")]),
    (4, "the king of dramas", [RES("The King of Dramas")]),
    (4, "protagonist dies", [ANY("Mr. Sunshine", "Youth of May")]),
    (5, "thriller without romance without zombies", [NG("Romance"), NT("Zombies")]),
    (8, "who directed Vincenzo", [DR("Kim Hee Won")]),
    (8, "same director as Goblin", [DR("Lee Eung Bok")]),
    (8, "a director falls in love", [("no director", lambda R, x: not x["debug"].get("director"))]),
    (9, "Park Seo Jun drama", [IN("Itaewon Class")]),
    (9, "Kim Woo Been", [C("Kim Woo Bin")]),
    (9, "Bae Su Ji", [C("Bae Suzy")]),
    (9, "lee family secrets", [("no actor", lambda R, x: x["debug"]["search_mode"] != "actor_based")]),
    (10, "every yumi's cells season", [ANY("Yumi's Cells")]),
    (10, "all school dramas", [("topic", lambda R, x: not x["debug"].get("similar_to"))]),
    (10, "all of the dr romantic seasons", [IN("Dr. Romantic")]),
    (12, "crime comedy", [OUT("Business Proposal", "What's Wrong with Secretary Kim")]),
    (12, "legal romance", [OUT("Business Proposal")]),
    (12, "music romance", [OUT("Business Proposal")]),
    (12, "romantic comedy", [IN("Business Proposal")]),
    (13, "he's a doctor and she's a chef", [("either", lambda R, x: x["debug"].get("lead_jobs"))]),
    (13, "actress playing a doctor", [AT("Doctor Female Lead", "Surgeon Female Lead", "Neurosurgeon Female Lead")]),
    (13, "the heroine works as a reporter", [AT("Reporter Female Lead", "Journalist Female Lead")]),
    (14, "heartbreaking ending where the hero dies", [OUT("Business Proposal")]),
    (14, "sad ending historical", [G("Historical")]),
    (15, "my fav kdrama is The Glory", [SIM("The Glory")]),
    (15, "favourite show was Healer", [SIM("Healer")]),
    (15, "my favorite genre is romance", [("no seed", lambda R, x: not x["debug"].get("similar_to"))]),
    (4, "new BL", [AT("Gay Romance"), Y(YEAR - 1, 2099)]),
    (4, "fox spirit", [ANY("Tale of the Nine-Tailed", "My Roommate Is a Gumiho")]),
    (5, "I hate love triangles", [NT("Love Triangle")]),
    (5, "family drama, no crime", [NG("Crime")]),
    (7, "Goblin but historical", [SIM(GOB), G("Historical")]),
    (7, "Healer but funny", [SIM("Healer"), G("Comedy")]),
    (8, "dramas made by Shin Won Ho", [DR("Shin Won Ho")]),
    (8, "other work by the director of Signal", [DR("Kim Won Suk")]),
    (9, "Lee Jong Suk and Bae Suzy", [IN("While You Were Sleeping", k=2)]),
    (15, "just binged Alchemy of Souls", [SIM("Alchemy of Souls")]),
    (15, "Vincenzo was amazing, what next", [SIM("Vincenzo")]),
    (15, "fans of The Glory", [SIM("The Glory")]),
    (16, "Cheese in the Trap", [OUT("Cheese in the Trap SP")]),
    (16, "The Heirs", [OUT("The Heirs Christmas Edition")]),
    (16, "Lee Min Ho", [OUT("The Heirs Christmas Edition")]),
    (16, "fantasy action", [("aired+genre", lambda R, x: all(yrs(d) and d["Genre"] for d in R))]),
    (16, "revenge billionaire", [("aired+genre", lambda R, x: all(yrs(d) and d["Genre"] for d in R))]),
    (16, "tvN short drama", [("no one-offs", lambda R, x: not any("PENing" in d["Title"] for d in R))]),
    (16, "All of Us Are Dead Season 2", [RES("All of Us Are Dead Season 2")]),
    (17, "dramas like Another Miss Oh", [ANY("My Mister", "My Liberation Notes", k=8)]),
    (17, "similar to The Glory", [ANY("Mr. Sunshine", "The Heirs", "Descendants of the Sun", "Secret Garden", GOB, k=8)]),
    (17, "like Vincenzo", [ANY("Good Manager", "The Fiery Priest", k=8)]),
    (17, "thrillers by Kim Eun Hee", [WR("Kim Eun Hee"), G("Thriller")]),
    (17, "Lee Woo Jung comedy", [WR("Lee Woo Jung"), G("Comedy")]),
    (17, "Kim Eun Sook 2016", [WR("Kim Eun Sook"), Y(2016, 2016)]),
    (17, "Kim Eun Sook without fantasy", [WR("Kim Eun Sook"), NG("Fantasy")]),
    (17, "Noh Hee Kyung", [WR("Noh Hee Kyung")]),
    (17, "written by Park Jae Bum", [WR("Park Jae Bum"), IN("Vincenzo")]),
    (17, "screenwriter of Crash Landing on You", [WR("Park Ji Eun")]),
    (17, "other dramas by the writer of The Glory", [WR("Kim Eun Sook")]),
    (17, "writer Kim Soon Ok", [WR("Kim Soon Ok")]),
    (17, "who wrote Itaewon Class", [("one writer", lambda R, x: bool(x["analysis"]["writers"]))]),
    (17, "Kim Eun Sook revenge", [WR("Kim Eun Sook"), IN("The Glory", k=1)]),
    (17, "drama about a screenwriter", [("no writer", lambda R, x: not x["analysis"]["writers"])]),
    (17, "drama where she wrote letters", [("no writer", lambda R, x: not x["analysis"]["writers"])]),
    (17, "dramas by Kim Won Suk", [DR("Kim Won Suk")]),
    (17, "Kim Tae Hee", [C("Kim Tae Hee")]),
    (17, "노희경 작가", [WR("Noh Hee Kyung")]),
    (18, "adapted from a webtoon", [OR("webtoon"), EX]),
    (18, "webtoon adaptations with romance", [OR("webtoon"), G("Romance")]),
    (18, "k-dramas made from web novels", [OR("web novel")]),
    (18, "drama based on a book", [OR("novel")]),
    (18, "based on real events", [OR("true story", "true events", "real events")]),
    (18, "school drama based on a webtoon", [OR("webtoon")]),
    (18, "original story not a webtoon", [("no webtoon", lambda R, x: not any("webtoon" in t for d in R for t in tags(d)))]),
    (18, "GL drama", [AT("Lesbian Romance", "Lesbian Relationship", "Lesbian Female Lead")]),
    (0, "Hyun Bin drama", [ANY("My Lovely Sam Soon", "Secret Garden", CL)]),
    (0, "Lee Dong Wook dramas", [IN("Tale of the Nine-Tailed", GOB)]),
    (0, "very short dramas", [E(1, 8)]),
    (0, "a short series", [("dramas", lambda R, x: len(R) == 8)]),
    (0, "the girl with short hair", [("no length", lambda R, x: not x["debug"].get("query_limits"))]),
    (0, "female prosecutor", [AT("Prosecutor Female Lead")]),
    (0, "lady judge", [ANY("The Judge from Hell", "Juvenile Justice", k=3)]),
    (0, "historical mystery", [G("Historical"), G("Mystery")]),
    (0, "crime comedy", [G("Crime"), G("Comedy")]),
    (0, "horror romance", [G("Horror"), G("Romance")]),
    (0, "youth thriller", [G("Youth"), G("Thriller")]),
    (0, "Seo Ji Hye", [OUT("Love All Play", "My Perfect Stranger")]),
    (0, "Jung Kyung Ho", [OUT("Recipe for Youth"), IN("Hospital Playlist")]),
    (0, "Nam Ji Hyun", [OUT("Love Cells", "Strongest Deliveryman")]),
    (0, "finished airing 2026 thrillers", [Y(2026, 2026), G("Thriller"), ENDED]),
    (0, "dramas that already ended", [ENDED]),
    (0, "I completed Goblin", [SIM(GOB)]),
    (0, "zombie drama 2020", [Y(2020, 2020)]),
    (0, "medical dramas 2023", [Y(2023, 2023), IN("Doctor Cha", "Daily Dose of Sunshine", k=4)]),
    (0, "school romance 2021", [Y(2021, 2021), G("Romance")]),
    (0, "Hyun Bin horror", [NEAR, C("Hyun Bin")]),
    (0, "Gong Yoo crime", [C("Gong Yoo")]),
]


def run(a):
    i, q, ch = a
    x = requests.get(B, params={"title": q, "top_n": 8, "debug": True}, headers=HEADERS, timeout=60).json()
    R = x.get("recommendations", [])
    bad = [] if R else ["NO RESULTS"]
    for n, f in ch:
        try:
            ok = f(R, x)
        except Exception as e:
            ok = False
            n += f" ({e!r})"
        if not ok:
            bad.append(n)
    return i, q, bad, [d["Title"] for d in R], x


with T(4) as t:
    res = list(t.map(run, A))
for i in range(19):
    r = [z for z in res if z[0] == i]
    print(f"item {i}: {sum(not z[2] for z in r)}/{len(r)}")
print()
for i, q, b, R, x in res:
    if b:
        print(
            f"[{i}] {q}\n    FAIL {b}\n    got {R}\n    dbg { ({k: v for k, v in x['debug'].items() if k in ('resolved_title', 'similar_to', 'twist', 'query_limits', 'search_mode', 'director', 'excluded_genres', 'translated') and v}) }"
        )
print("total", sum(not z[2] for z in res), len(res))
sys.exit(0 if all(not z[2] for z in res) else 1)
