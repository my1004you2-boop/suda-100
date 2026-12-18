"""미니 사전: 기본 정보는 Free Dictionary API, 이 대화 속 뜻은 Gemini. 둘 다 data/dict_cache.json에 캐시한다.

Free Dictionary(https://dictionaryapi.dev)에는 찾는 영어 단어만 보낸다. 키나 대화 내용은 보내지 않는다.
"""

import json
import threading
import urllib.error
import urllib.parse
import urllib.request

from talk import rules
from talk.llm import LLM, LLMError
from talk.store import Store

CACHE_FILE = "dict_cache.json"
FREE_DICT_URL = "https://api.dictionaryapi.dev/api/v2/entries/en/{word}"

POS_KO = {"noun": "명사", "verb": "동사", "adjective": "형용사", "adverb": "부사", "pronoun": "대명사",
          "preposition": "전치사", "conjunction": "접속사", "interjection": "감탄사", "determiner": "한정사",
          "phrase": "구", "idiom": "관용구", "phrasal verb": "구동사"}

EXPLAIN_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "lemma": {"type": "STRING"},
        "pos": {"type": "STRING"},
        "meaning_ko": {"type": "STRING"},
        "context_ko": {"type": "STRING"},
        "stage": {"type": "STRING", "enum": ["colloquial", "slang", "idiom"], "nullable": True},
    },
    "required": ["lemma", "pos", "meaning_ko", "context_ko"],
}

EXPLAIN_PROMPT = (
    "You are a compact English-Korean learner's dictionary. The user hovered over an English word or phrase "
    "in a conversation. Return JSON: lemma = dictionary form (e.g. went → go; keep phrases as phrases), "
    "pos = part of speech in English (noun, verb, adjective, adverb, phrase, phrasal verb, idiom, ...), "
    "meaning_ko = the most common Korean meaning in a few words, context_ko = one short Korean sentence "
    "explaining what it means IN THIS SENTENCE, stage = colloquial, slang or idiom if it is one, else null."
)

_lock = threading.Lock()


def _key(text: str) -> str:
    return " ".join((text or "").lower().split())


class Dictionary:
    def __init__(self, store: Store, fetch=None):
        self.store = store
        self._fetch = fetch or _fetch_free

    # 캐시: {"free": {word: entry|None}, "ctx": {"word||sentence": explain}}
    def _cache(self) -> dict:
        c = self.store.load_json(CACHE_FILE, None)
        if not isinstance(c, dict):
            c = {}
        c.setdefault("free", {})
        c.setdefault("ctx", {})
        return c

    def _put(self, section: str, key: str, value) -> None:
        with _lock:
            c = self._cache()
            part = c[section]
            part.pop(key, None)
            part[key] = value
            while len(part) > rules.DICT_CACHE_MAX:
                part.pop(next(iter(part)))
            self.store.save_json(CACHE_FILE, c)

    def free(self, word: str) -> dict | None:
        """{word, ipa, audio, meanings: [{pos, definition, example}]} 또는 None (못 찾음·연결 안 됨)."""
        k = _key(word)
        if not k:
            return None
        c = self._cache()["free"]
        if k in c:
            return c[k]
        try:
            entry = self._fetch(k)
        except OSError:
            return None   # 연결 문제는 캐시하지 않는다 (다음에 다시 시도)
        self._put("free", k, entry)
        return entry

    def explain(self, llm: LLM | None, text: str, sentence: str) -> dict | None:
        k = _key(text) + "||" + " ".join((sentence or "").split())
        c = self._cache()["ctx"]
        if k in c:
            return c[k]
        if llm is None:
            return None
        try:
            data = llm.generate_json(EXPLAIN_PROMPT, [("user", f"Word: {text}\nSentence: {sentence}")],
                                     EXPLAIN_SCHEMA)
        except LLMError:
            return None
        out = {"lemma": str(data.get("lemma") or text), "pos": str(data.get("pos") or ""),
               "meaning_ko": str(data.get("meaning_ko") or ""), "context_ko": str(data.get("context_ko") or ""),
               "stage": data.get("stage") if data.get("stage") in ("colloquial", "slang", "idiom") else None}
        self._put("ctx", k, out)
        return out

    def lookup(self, llm: LLM | None, text: str, sentence: str = "") -> dict:
        """화면용 한 덩어리. 구(여러 단어)는 Free Dictionary가 거의 없어서 Gemini 설명만 쓴다."""
        text = " ".join((text or "").split()).strip(" .,!?;:\"'")
        ctx = self.explain(llm, text, sentence)
        lemma = (ctx or {}).get("lemma") or text
        entry = self.free(lemma) if len(lemma.split()) == 1 else None
        if entry is None and lemma.lower() != text.lower() and len(text.split()) == 1:
            entry = self.free(text)
        pos = (ctx or {}).get("pos") or (entry["meanings"][0]["pos"] if entry and entry["meanings"] else "")
        return {
            "text": text,
            "lemma": lemma,
            "pos": pos,
            "pos_ko": POS_KO.get(pos.lower(), pos),
            "ipa": (entry or {}).get("ipa", ""),
            "meaning_ko": (ctx or {}).get("meaning_ko", ""),
            "context_ko": (ctx or {}).get("context_ko", ""),
            "stage": (ctx or {}).get("stage"),
            "definitions": (entry or {}).get("meanings", [])[:3],
            "found": bool(ctx or entry),
        }


def parse_free(raw) -> dict | None:
    if not isinstance(raw, list) or not raw or not isinstance(raw[0], dict):
        return None
    first = raw[0]
    ipa = first.get("phonetic") or next((p.get("text") for p in first.get("phonetics", []) if p.get("text")), "")
    meanings = []
    for e in raw:
        for m in e.get("meanings", []):
            d = (m.get("definitions") or [{}])[0]
            if d.get("definition"):
                meanings.append({"pos": m.get("partOfSpeech", ""), "definition": d["definition"],
                                 "example": d.get("example", "")})
    return {"word": first.get("word", ""), "ipa": ipa or "", "meanings": meanings[:5]}


def _fetch_free(word: str) -> dict | None:
    url = FREE_DICT_URL.format(word=urllib.parse.quote(word))
    req = urllib.request.Request(url, headers={"User-Agent": "SudaBaekdan/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=rules.DICT_TIMEOUT_SECONDS) as r:
            return parse_free(json.loads(r.read().decode("utf-8")))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None     # 사전에 없는 단어 (캐시해 둔다)
        raise OSError(str(e)) from e
    except ValueError:
        return None
