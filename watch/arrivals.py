"""Finds reports about people arriving in the home country (Jamaica) outside the normal entry points, being found
there without permission to stay, or being returned home.

Why this exists: local headlines name the people, not the topic. "28 Haitians in custody after arrival in Portland"
has no word such as "migrant", so the ordinary word lists skipped it.

The rule is the same for every nationality. A report needs all three:
  1. people named by nationality ("Haitians", "Cuban nationals") or a country they are said to be fleeing;
  2. words about irregular arrival, stay or return ("landed in", "by boat", "illegal entry", "repatriated");
  3. a sign that it happened in the home country: its name, one of its places (config.yaml, home_landing_places), or a
     local publisher (home_publishers) writing about no other country.
Nationality is used only to sort reports into this list. It never adds review-priority points.
"""
import os
import re

from . import extract
from .journey import DEMONYMS

fold = extract.fold
SITE = {"home": "Jamaica", "places": [], "publishers": set()}


def setup(site):
    SITE["home"] = site.get("home_country", "")
    SITE["places"] = site.get("home_landing_places") or []
    SITE["publishers"] = {fold(p) for p in site.get("home_publishers") or []}


_DEM = "|".join(sorted((re.escape(d) for d in DEMONYMS if d not in ("uk", "u.s.")), key=len, reverse=True))
_PEOPLE = re.compile(r"(?<![\w.])(" + _DEM + r")(s?)(?!\w)")
# words that are about irregular movement on their own
_MOVE = re.compile(
    r"(?<!\w)(?:illegal(?:ly)?[- ](?:entry|entries|enter\w*|arriv\w*|land\w*|migra\w*|immigra\w*|(?:\w+ )?immigration)|"
    r"(?:enter\w*|arriv\w*|land\w*|came|working)(?: \w+){0,3} illegally|undocumented|irregular(?:ly)? (?:arriv\w*|migra\w*|entry)|"
    r"by boat|boat ?loads?|came ashore|rafters?|repatriat\w*|deport\w*|(?:sent|returned|taken) (?:back )?(?:home|to haiti|to cuba)|"
    r"returned after|aliens act|immigration (?:laws?|crackdown|offen[cs]es?|breach\w*)|migrants?|asylum|"
    r"fleeing|(?:coastal|maritime) (?:borders?|security)|repatriad\w*|deportad\w*|balser\w*|rapatri\w*)(?!\w)")
# words that count only when the people are the subject ("13 Haitians detained") and no other crime is named
_STOP = re.compile(r"(?<!\w)(?:detain\w*|custody|apprehend\w*|intercept\w*|arrest\w*|picked up|rounded up|stranded|"
                   r"land(?:s|ed|ing)? (?:in|at|on|near|off|along)|ashore)(?!\w)")
_OTHER_CRIME = re.compile(r"(?<!\w)(?:cocaine|ganja|marijuana|drugs?|guns?|firearms?|ammunition|murder\w*|robber\w*|rape\w*|"
                          r"fraud|scam\w*|wounding|lottery|fishing|poach\w*|conch|lobsters?)(?!\w)")
_RETURN = re.compile(r"(?<!\w)(?:repatriat\w*|deport\w*|(?:sent|returned) (?:back )?(?:home|to haiti|to cuba)|returned after|"
                     r"repatriad\w*|deportad\w*|rapatri\w*)(?!\w)")
# a round-up or a warning ("160 arrested this year", "UN warns..."), not one case: shown as an Update, so it is not scored
_ROUNDUP = re.compile(r"(?<!\w)(?:this year|so far|since (?:january|the start)|warns?|warned|fears?)(?!\w)")
_COUNT = re.compile(r"(?<![\w.,])(\d[\d,]*|" + "|".join(extract.NUMBER_WORDS) + r")\s+(?:more\s+)?(?:" + _DEM + r")s?(?!\w)")

# the country list leaves out the bare short form "US" (it is also a word), so a local paper's US news is told apart here
_US = re.compile(r"(?<!\w)(?:US|U\.S\.|Florida|Miami|Trump)(?!\w)")


def _word(w, text):
    return re.search(r"(?<!\w)" + re.escape(fold(w)) + r"(?!\w)", text)


def nationalities(text):
    """Countries whose people are named in the text, in order, without the home country."""
    out = []
    for m in _PEOPLE.finditer(fold(text)):
        c = DEMONYMS[m.group(1)]
        if c != SITE["home"] and c not in out:
            out.append(c)
    alt = extract._country_alternation()
    for m in re.finditer(r"(?<!\w)(?:fleeing|flee|fled)\s+(" + alt + r")(?!\w)|"
                         r"(?<!\w)(" + alt + r")\s+(?:deportations?|repatriations?|migrants?|arrivals?)(?!\w)", fold(text)):
        c = extract._canonical(m.group(1) or m.group(2))
        if c and c != SITE["home"] and c not in out:
            out.append(c)
    return out


def _at_home(t, text, source, people):
    if any(_word(p, t) for p in SITE["places"]) or _word(SITE["home"], t):
        return True
    if _US.search(text):
        return False
    others = [c for c in extract.find_countries(text) if c != SITE["home"] and c not in people]
    return fold(source) in SITE["publishers"] and not others


def match(text, source=""):
    """None, or {"nationalities": [...], "returned": bool, "people": n} when the text is about an irregular arrival,
    stay or return in the home country."""
    t = fold(text)
    people = nationalities(text)
    if not people or not SITE["home"]:
        return None
    moved = _MOVE.search(t)
    if not moved:
        plural = any(m.group(2) for m in _PEOPLE.finditer(t))
        if not (plural and _STOP.search(t)) or _OTHER_CRIME.search(t):
            return None
    if not _at_home(t, text, source, people):
        return None
    n = max([extract._to_int(m.group(1)) for m in _COUNT.finditer(t)] or [0])
    return {"nationalities": people, "returned": bool(_RETURN.search(t)), "stopped": bool(_STOP.search(t)),
            "roundup": bool(_ROUNDUP.search(t)), "people": n}


def tag(ev):
    """Marks a stored report as an arrival (the website's "Arrivals in Jamaica" section) or clears an old mark."""
    ev.pop("arrival", None)
    text = ". ".join(x for x in (ev.get("title"), ev.get("summary"), (ev.get("article") or {}).get("lead")) if x)
    m = match(text, ev.get("source", ""))
    if m:
        ev["arrival"] = m["nationalities"]
        ev["home"] = ev["region"] = True
    return ev


def load(path):
    """The sourced timeline (arrivals.yaml), newest first, ready for the website."""
    import yaml
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        d = yaml.safe_load(f) or {}
    for x in d.get("timeline") or []:
        x["date"] = str(x["date"])
    return {"checked": str(d.get("checked", "")), "figures": d.get("figures") or [],
            "context": d.get("context") or [],
            "timeline": sorted(d.get("timeline") or [], key=lambda x: x["date"], reverse=True)}
