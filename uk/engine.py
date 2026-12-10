"""Engine: detects Bulgarian written in Latin letters ("shlyokavitsa" / phonetic
style like "towa", "bylgarski", "6te", "kakvo") and converts it to Cyrillic.

No external dependencies. Everything is offline.
"""
from __future__ import annotations

import json
import math
import os
import re
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")


def _load_words(name: str) -> set[str]:
    return _read_words(os.path.join(DATA, name))


def _read_words(path: str) -> set[str]:
    words: set[str] = set()
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            for w in line.split():
                words.add(w.lower())
    return words


# ---------------------------------------------------------------- n-gram model
class CharModel:
    """Interpolated character trigram model."""

    def __init__(self) -> None:
        self.tri = defaultdict(lambda: defaultdict(int))
        self.bi = defaultdict(lambda: defaultdict(int))
        self.uni = defaultdict(int)
        self.total = 0

    def train(self, word: str, weight: int = 1) -> None:
        s = "^^" + word + "$"
        for i in range(2, len(s)):
            a, b, c = s[i - 2], s[i - 1], s[i]
            self.tri[a + b][c] += weight
            self.bi[b][c] += weight
            self.uni[c] += weight
            self.total += weight

    def finish(self) -> None:
        self.tri_tot = {k: sum(v.values()) for k, v in self.tri.items()}
        self.bi_tot = {k: sum(v.values()) for k, v in self.bi.items()}
        self.vocab = len(self.uni) + 1

    def _p(self, a: str, b: str, c: str) -> float:
        p1 = (self.uni.get(c, 0) + 0.5) / (self.total + 0.5 * self.vocab * 4)
        bt = self.bi_tot.get(b, 0)
        p2 = self.bi[b].get(c, 0) / bt if bt else 0.0
        tt = self.tri_tot.get(a + b, 0)
        p3 = self.tri[a + b].get(c, 0) / tt if tt else 0.0
        return 0.55 * p3 + 0.33 * p2 + 0.12 * p1

    def logprob(self, word: str, end: bool = True) -> float:
        s = "^^" + word + ("$" if end else "")
        lp = 0.0
        for i in range(2, len(s)):
            lp += math.log(self._p(s[i - 2], s[i - 1], s[i]))
        return lp


# ------------------------------------------------- Cyrillic -> Latin (training)
_STYLES = [
    # chat style
    dict(а="a", б="b", в="v", г="g", д="d", е="e", ж="zh", з="z", и="i", й="i", к="k", л="l",
         м="m", н="n", о="o", п="p", р="r", с="s", т="t", у="u", ф="f", х="h", ц="c", ч="ch",
         ш="sh", щ="sht", ъ="a", ь="y", ю="yu", я="ya"),
    # phonetic-keyboard style ("towa", "bylgarski", "moq")
    dict(а="a", б="b", в="w", г="g", д="d", е="e", ж="j", з="z", и="i", й="j", к="k", л="l",
         м="m", н="n", о="o", п="p", р="r", с="s", т="t", у="u", ф="f", х="h", ц="c", ч="ch",
         ш="sh", щ="sht", ъ="y", ь="x", ю="iu", я="q"),
    # digits style ("4ovek", "6te", "kude")
    dict(а="a", б="b", в="v", г="g", д="d", е="e", ж="j", з="z", и="i", й="i", к="k", л="l",
         м="m", н="n", о="o", п="p", р="r", с="s", т="t", у="u", ф="f", х="h", ц="c", ч="4",
         ш="6", щ="6t", ъ="u", ь="i", ю="iu", я="ia"),
    # pure phonetic-keyboard keys ("`", "[", "]", "\\")
    dict(а="a", б="b", в="w", г="g", д="d", е="e", ж="v", з="z", и="i", й="j", к="k", л="l",
         м="m", н="n", о="o", п="p", р="r", с="s", т="t", у="u", ф="f", х="h", ц="c", ч="`",
         ш="[", щ="]", ъ="y", ь="x", ю="\\", я="q"),
]

# Shifted symbol keys = capital letters on the phonetic keyboard
_SYM_LOWER = {"~": "`", "{": "[", "}": "]", "|": "\\"}


def _norm(word: str) -> str:
    return "".join(_SYM_LOWER.get(c, c) for c in word).lower()


def _is_upper(c: str) -> bool:
    return c.isupper() or c in _SYM_LOWER


# Phonetic mode: one key = one letter, like the Bulgarian phonetic keyboard
PHONETIC_STYLE = 3
PHONETIC = {v: k for k, v in _STYLES[PHONETIC_STYLE].items()}


def phonetic(word: str) -> str:
    """Letter by letter, no guessing: v=ж, j=й, y=ъ, q=я, x=ь, "ia" = иа."""
    out = []
    for c in word:
        low = _SYM_LOWER.get(c, c.lower())
        cyr = PHONETIC.get(low)
        if cyr is None:
            out.append(c)
        else:
            out.append(cyr.upper() if _is_upper(c) else cyr)
    return "".join(out)


def cyr_to_lat(word: str, style: int) -> str:
    m = _STYLES[style]
    return "".join(m.get(ch, ch) for ch in word)


# ------------------------------------------------- Latin -> Cyrillic options
# (latin chunk) -> [(cyrillic, penalty)]  penalty is a log-weight (0 = default)
_OPTS: dict[str, list[tuple[str, float]]] = {
    "sht": [("щ", 0.0), ("шт", -1.5)],
    "6t": [("щ", 0.0), ("шт", -1.5)],
    "sh": [("ш", 0.0), ("сх", -2.5)],
    "ch": [("ч", 0.0)],
    "zh": [("ж", 0.0), ("зх", -3.0)],
    "kh": [("х", 0.0), ("кх", -2.0)],
    "ts": [("тс", 0.0), ("ц", -0.8)],
    "tz": [("ц", 0.0)],
    "dzh": [("дж", 0.0)],
    "dj": [("дж", 0.0)],
    "ya": [("я", 0.0)],
    "yu": [("ю", 0.0)],
    "yo": [("йо", 0.0), ("ьо", -0.5)],
    "ia": [("ия", 0.0), ("я", -0.6)],
    "iu": [("ю", 0.0), ("ию", -0.8)],
    # j is ж (phonetic keyboard, "kaja"); "ja" = я only when that gives a known word ("moja")
    "ja": [("я", -3.0), ("жа", 0.0)],
    "ju": [("ю", -3.0), ("жу", 0.0)],
    "a": [("а", 0.0), ("ъ", -1.3)],
    "b": [("б", 0.0)],
    "c": [("ц", 0.0)],
    "d": [("д", 0.0)],
    "e": [("е", 0.0)],
    "f": [("ф", 0.0)],
    "g": [("г", 0.0)],
    "h": [("х", 0.0)],
    "i": [("и", 0.0), ("й", -1.0)],
    "j": [("ж", 0.0), ("й", -0.8)],
    "k": [("к", 0.0)],
    "l": [("л", 0.0)],
    "m": [("м", 0.0)],
    "n": [("н", 0.0)],
    "o": [("о", 0.0)],
    "p": [("п", 0.0)],
    "q": [("я", 0.0)],
    "r": [("р", 0.0)],
    "s": [("с", 0.0)],
    "t": [("т", 0.0)],
    "u": [("у", 0.0)],
    "v": [("в", 0.0), ("ж", -3.0)],  # ж only for a known word ("vivot"; "vena" stays вена)
    "w": [("в", 0.0)],
    "x": [("х", 0.0), ("ь", -1.2), ("кс", -1.5)],
    "y": [("ъ", 0.0), ("й", -0.7)],
    "z": [("з", 0.0)],
    "4": [("ч", 0.0)],
    "6": [("ш", 0.0)],
    "'": [("ь", 0.0)],
    "`": [("ч", 0.0)],
    "[": [("ш", 0.0)],
    "]": [("щ", 0.0)],
    "\\": [("ю", 0.0)],
}
_MAXKEY = max(len(k) for k in _OPTS)
FREQ_BONUS = 5.5  # a word from bg_freq.txt: less than one from bg_words.txt (8)
# ъ almost never follows a vowel: there "y" is й ("boyler", "moy", "kray")
_CYR_VOWELS = set("аеиоуъюя")
_Y_AFTER_VOWEL = [("й", 0.0), ("ъ", -1.5)]

_BG_SUFFIXES = sorted(
    """ите ата ята ото ето ът ят та то те а я и о е ия ият ията ии ове ища ски ска ско ски
    ах ахме ахте аха ях яхме яха ям яш ем еш ете ат ят им иш ихме ихте иха ше л ла ло ли
    ам аш аме ате ва ваш ваме вате ват вам ен на но ни ия ина ен ост ството ство""".split(),
    key=len, reverse=True)
_EN_SUFFIXES = ["ings", "ing", "ies", "ied", "ers", "est", "ed", "es", "er", "ly", "s", "d"]

_LATIN_WORD = re.compile(r"^[a-z0-9'`\[\]\\]+$")
_CYR = re.compile(r"[Ѐ-ӿ]")
_LATIN_IN_WORD = re.compile(r"[A-Za-z`~\[\]{}\\|]")


def is_mixed(word: str) -> bool:
    """Cyrillic and Latin letters in one word: a converted word fixed with Backspace."""
    return bool(_CYR.search(word) and _LATIN_IN_WORD.search(word))


_PUNCT_PRE = "\"'(«„"
_PUNCT_SUF = ",.?!:;\"')»“"


def split_mixed(word: str) -> tuple[str, str, str]:
    """-> (prefix, core, suffix) for a mixed word: punctuation around it stays as is."""
    core = word.lstrip(_PUNCT_PRE)
    pre = word[:len(word) - len(core)]
    body = core.rstrip(_PUNCT_SUF)
    return pre, body, core[len(body):]


def resume_word(last: dict | None) -> list[str]:
    """Backspace right after a word and its space: the word is on the screen again, in
    front of the cursor, exactly as it was left (converted or not). Follow it again."""
    if not last or not last.get("space"):
        return []
    return list(last["cyr"] if last["converted"] else last["latin"])


class Engine:
    def __init__(self, user_file: str | None = None, my_words_file: str | None = None) -> None:
        self.bg = _load_words("bg_words.txt")
        if my_words_file and os.path.exists(my_words_file):
            try:  # the user's own words, in Cyrillic ("триъгълник")
                self.bg |= {w for w in _read_words(my_words_file) if _CYR.search(w)}
            except Exception:
                pass
        self.en = _load_words("en_words.txt")
        # 20 000 frequent forms: only help to pick the letters ("vabi" -> жаби, "vena" -> вена),
        # they do not make a word Bulgarian ("but" stays English, not "бут")
        self.bg_freq = _load_words("bg_freq.txt") - self.bg
        self.user_file = user_file
        self.phonetic = False  # True: one key = one letter (v=ж, j=й, y=ъ), no guessing
        self.user_bg: set[str] = set()
        self.user_en: set[str] = set()
        self._load_user()

        self.bg_stems = self._stems(self.bg, _BG_SUFFIXES)

        self.cyr_model = CharModel()
        self.bg_lat = CharModel()
        self.en_lat = CharModel()
        self.bg_phon = CharModel()  # Bulgarian written with the phonetic keys only
        for w in self.bg:
            if "-" in w:
                continue
            self.cyr_model.train(w)
            for st in range(len(_STYLES)):
                self.bg_lat.train(cyr_to_lat(w, st))
            self.bg_phon.train(cyr_to_lat(w, PHONETIC_STYLE))
            if "й" in w:  # й is also written "y" ("moy", "boyler")
                self.bg_lat.train(cyr_to_lat(w.replace("й", "y"), 0))
        for w in self.en:
            if "'" not in w:
                self.en_lat.train(w, 3)
        self.cyr_model.finish()
        self.bg_lat.finish()
        self.en_lat.finish()
        self.bg_phon.finish()

    # ---------------------------------------------------------- user learning
    def _load_user(self) -> None:
        if not self.user_file or not os.path.exists(self.user_file):
            return
        try:
            with open(self.user_file, encoding="utf-8") as f:
                d = json.load(f)
            self.user_bg = set(d.get("bg", []))
            self.user_en = set(d.get("en", []))
        except Exception:
            pass

    def _save_user(self) -> None:
        if not self.user_file:
            return
        os.makedirs(os.path.dirname(self.user_file), exist_ok=True)
        with open(self.user_file, "w", encoding="utf-8") as f:
            json.dump({"bg": sorted(self.user_bg), "en": sorted(self.user_en)}, f,
                      ensure_ascii=False, indent=1)

    def learn(self, word: str, lang: str) -> None:
        if _CYR.search(word):  # a half-converted word fixed with Backspace: not a word to keep
            return
        w = word.lower()
        if lang == "bg":
            self.user_en.discard(w)
            self.user_bg.add(w)
        else:
            self.user_bg.discard(w)
            self.user_en.add(w)
        self._save_user()

    # ---------------------------------------------------------------- helpers
    @staticmethod
    def _stems(words: set[str], suffixes: list[str]) -> set[str]:
        stems = set()
        for w in words:
            stems.add(w)
            for suf in suffixes:
                if w.endswith(suf) and len(w) - len(suf) >= 3:
                    stems.add(w[: -len(suf)])
        return stems

    def _bg_stem_hit(self, cyr: str) -> bool:
        if len(cyr) < 4:
            return False
        for suf in _BG_SUFFIXES:
            if cyr.endswith(suf) and len(cyr) - len(suf) >= 3:
                if cyr[: -len(suf)] in self.bg_stems:
                    return True
        return False

    def _en_known(self, w: str) -> tuple[bool, bool]:
        if w in self.en:
            return True, False
        for suf in _EN_SUFFIXES:
            if w.endswith(suf) and len(w) - len(suf) >= 3:
                base = w[: -len(suf)]
                if base in self.en or base + "e" in self.en:
                    return False, True
                if len(base) > 3 and base[-1] == base[-2] and base[:-1] in self.en:
                    return False, True
        return False, False

    @staticmethod
    def _restore_case(src: str, out: str) -> str:
        letters = [c for c in src if c.isalpha() or c in "`[]\\" or c in _SYM_LOWER]
        if len(letters) > 1 and all(_is_upper(c) for c in letters):
            return out.upper()
        if src[:1] and _is_upper(src[0]):
            return out[:1].upper() + out[1:]
        return out

    # ------------------------------------------------------- transliteration
    def transliterate(self, word: str) -> tuple[str, bool, bool]:
        """Return (best_cyrillic, exact_dict_hit, stem_hit). Case is preserved."""
        if self.phonetic:
            cyr = phonetic(word)
            low = cyr.lower()
            exact = low in self.bg
            return cyr, exact, (not exact) and (low in self.bg_freq or self._bg_stem_hit(low))
        w = _norm(word)
        n = len(w)
        beams: list[dict[str, float]] = [dict() for _ in range(n + 1)]
        beams[0][""] = 0.0
        K = 40
        for pos in range(n):
            if not beams[pos]:
                continue
            items = sorted(beams[pos].items(), key=lambda kv: kv[1], reverse=True)[:K]
            for prefix, score in items:
                matched = False
                for L in range(min(_MAXKEY, n - pos), 0, -1):
                    chunk = w[pos:pos + L]
                    opts = _OPTS.get(chunk)
                    if not opts:
                        continue
                    if chunk == "y" and prefix and prefix[-1] in _CYR_VOWELS:
                        opts = _Y_AFTER_VOWEL
                    matched = True
                    for cyr, pen in opts:
                        new = prefix + cyr
                        sc = score + pen
                        old = beams[pos + L].get(new)
                        if old is None or sc > old:
                            beams[pos + L][new] = sc
                if not matched:  # unknown char, keep as is
                    new = prefix + w[pos]
                    beams[pos + 1][new] = max(beams[pos + 1].get(new, -1e9), score)
            # prune the next positions lightly using the model
            for nxt in range(pos + 1, min(pos + _MAXKEY, n) + 1):
                b = beams[nxt]
                if len(b) > K * 3:
                    ranked = sorted(b.items(),
                                    key=lambda kv: kv[1] + self.cyr_model.logprob(kv[0], end=False),
                                    reverse=True)[:K * 2]
                    beams[nxt] = dict(ranked)

        best, best_sc, best_exact, best_stem = w, -1e18, False, False
        for cand, pen in beams[n].items():
            exact = cand in self.bg
            stem = (not exact) and self._bg_stem_hit(cand)
            freq = (not exact) and cand in self.bg_freq
            sc = pen + self.cyr_model.logprob(cand) + (
                8.0 if exact else FREQ_BONUS if freq else 3.0 if stem else 0.0)
            if sc > best_sc:
                best, best_sc, best_exact, best_stem = cand, sc, exact, stem
        return self._restore_case(word, best), best_exact, best_stem

    def _c_as_ch(self, word: str) -> tuple[str, bool, bool]:
        """Best transliteration where some single "c" (not "ch") is read as ч."""
        best = ("", False, False)
        for i, ch in enumerate(word):
            if ch not in "cC" or word[i + 1:i + 2] in ("h", "H"):
                continue
            r = self.transliterate(word[:i] + ("4" if ch == "c" else "~") + word[i + 1:])
            r = (self._restore_case(word, r[0]), r[1], r[2])
            if r[1]:
                return r
            if r[2] and not best[2]:
                best = r
        return best

    def convert_mixed(self, word: str) -> str:
        """A converted word fixed with Backspace ("бъде[е"): keep the Cyrillic letters,
        convert the Latin ones. The word is Bulgarian already, so no language check."""
        if not _LATIN_IN_WORD.search(word):
            return word
        out = self.transliterate(word)[0]
        cyr = [c for c in word if _CYR.match(c)]
        if len(cyr) > 1 and all(c.isupper() for c in cyr):
            out = out.upper()
        return out

    # -------------------------------------------------------------- features
    _EN_FEATS = [
        (re.compile(r"th"), -2.5), (re.compile(r"wh"), -3.0), (re.compile(r"ph"), -2.0),
        (re.compile(r"qu"), -3.0), (re.compile(r"ck(?![aio]$)"), -2.5), (re.compile(r"tion"), -3.0),
        (re.compile(r"ing$"), -2.5), (re.compile(r"ough"), -3.0), (re.compile(r"gh"), -2.0),
        (re.compile(r"ee"), -1.2), (re.compile(r"oo"), -1.0), (re.compile(r"ou"), -1.2),
        (re.compile(r"ea"), -0.8), (re.compile(r"ly$"), -1.0), (re.compile(r"ed$"), -0.8),
        (re.compile(r"'"), -3.0), (re.compile(r"[aeiou]y$"), -0.8), (re.compile(r"ss$"), -1.0),
        (re.compile(r"[^aeiou]e$"), -0.3),
    ]
    _BG_FEATS = [
        (re.compile(r"[a-z][46]|[46][a-z]"), 4.0),
        (re.compile(r"[`\[\]\\]"), 5.0),
        (re.compile(r"q(?!u)"), 3.0),
        (re.compile(r"zh|sht|6t|yy|iq|yq"), 2.0),
        (re.compile(r"(ite|ata|iata|qta|ovo|ski|ska|sko|cki|cka|cko|shte|ahme|ahte|ihme|ihte|yat|qt|ish|ash|iq)$"), 1.2),
        (re.compile(r"w[bcdfgklmnprstvz]|[bcdfgklmnprstz]w"), 1.5),
        (re.compile(r"[bcdfgklmnprstvz]y[bcdfgklmnprstvz]"), 0.8),
        (re.compile(r"^(v|s|k|ot|na|za|po|pri|bez|pre|raz|iz|do)[bcdfgklmnprstvz]"), 0.4),
    ]

    def _features(self, w: str) -> float:
        f = 0.0
        for rx, v in self._EN_FEATS:
            if rx.search(w):
                f += v
        for rx, v in self._BG_FEATS:
            if rx.search(w):
                f += v
        return f

    # ---------------------------------------------------------------- decide
    def analyze(self, word: str, context: str | None = None) -> dict:
        """Decide if `word` (typed in Latin) is Bulgarian.

        Returns {"lang": "bg"|"en"|None, "cyr": str, "score": float}.
        lang None means "not a word we should touch" (numbers, urls...).
        """
        w = _norm(word)
        res = {"lang": None, "cyr": word, "score": 0.0}
        if not w or not _LATIN_WORD.match(w) or not re.search(r"[a-z]", w):
            return res
        if re.search(r"[0-35789]", w) or (self.phonetic and re.search(r"[46]", w)):
            return res
        if w.strip("'") != w:
            return res
        # A lone capital "I" is English ("I hope ..."). Lower-case "i" can still be "и".
        if word == "I":
            res["lang"] = "en"
            return res

        if w in self.user_en:
            res["lang"] = "en"
            return res
        cyr, bg_exact, bg_stem = self.transliterate(word)
        if not bg_exact and "c" in w and not self.phonetic:
            # "pricina" = причина: c written for ч (č without the hook). Only take it
            # when that gives a known word, so "cvete" stays цвете.
            alt, alt_exact, alt_stem = self._c_as_ch(word)
            if alt_exact or (alt_stem and not bg_stem):
                cyr, bg_exact, bg_stem = alt, alt_exact, alt_stem
        res["cyr"] = cyr
        if w in self.user_bg:
            res["lang"] = "bg"
            res["score"] = 99
            return res

        en_exact, en_stem = self._en_known(w)

        s = 0.0
        bg_model = self.bg_phon if self.phonetic else self.bg_lat
        diff = bg_model.logprob(w) - self.en_lat.logprob(w)
        s += max(-8.0, min(8.0, diff)) * 0.6
        s += self._features(w)
        if bg_exact:
            s += 6.0
        elif bg_stem:
            s += 2.0
        if en_exact:
            s -= 6.0
        elif en_stem:
            s -= 3.0
        if context == "bg":
            s += 1.6
        elif context == "en":
            s -= 1.6
        else:
            s -= 0.5  # slight preference to leave text untouched
        res["score"] = round(s, 2)
        res["lang"] = "bg" if s > 0 else "en"
        return res


class Context:
    """Language of the last few words of the current sentence.

    After a Bulgarian word the context is Bulgarian ("6te go ..." -> "ще го").
    One English word inside a Bulgarian sentence ("dobro idea, no ...") does not switch
    it to English: then the last 4 words vote, the most recent ones count more.
    A sentence end (. ? !) starts from scratch.
    """

    WEIGHTS = (1.0, 0.8, 0.6, 0.4)

    def __init__(self) -> None:
        self.hist: list[str] = []

    def clear(self) -> None:
        self.hist = []

    def push(self, lang: str) -> None:
        self.hist.insert(0, lang)
        del self.hist[len(self.WEIGHTS):]

    def set_last(self, lang: str) -> None:
        """The last word was flipped with Ctrl+Space."""
        if self.hist:
            self.hist[0] = lang
        else:
            self.push(lang)

    @property
    def value(self) -> str | None:
        if not self.hist:
            return None
        if self.hist[0] == "bg":
            return "bg"
        score = sum(w if lang == "bg" else -w for w, lang in zip(self.WEIGHTS, self.hist))
        if score > 0:
            return "bg"
        if score < 0:
            return "en"
        return None


SENTENCE_END = ".?!"


def default_user_file() -> str:
    # Windows: %APPDATA%; Linux: ~/.config
    base = (os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME")
            or os.path.join(os.path.expanduser("~"), ".config"))
    return os.path.join(base, "UniversalKeyboard", "user_words.json")


def default_my_words_file() -> str:
    """The user's own Bulgarian words. Lives outside the program folder,
    so a new version does not overwrite it."""
    return os.path.join(os.path.dirname(default_user_file()), "moi_dumi.txt")


MY_WORDS_HEADER = """# Моите думи: пиши ги на кирилица, една или повече на ред, разделени с интервал.
# Добави и формите: триъгълник триъгълника триъгълници
# Запиши файла и пусни програмата наново.
"""


def ensure_my_words_file(path: str) -> None:
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(MY_WORDS_HEADER)
