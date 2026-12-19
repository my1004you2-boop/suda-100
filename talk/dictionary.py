"""미니 사전: 기본 정보는 Free Dictionary API, 이 대화 속 뜻은 Gemini. 둘 다 data/dict_cache.json에 캐시한다.

Free Dictionary(https://dictionaryapi.dev)에는 찾는 영어 단어만 보낸다. 키나 대화 내용은 보내지 않는다.
"""

import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request

from talk import rules
from talk.llm import LLM, LLMError
from talk.store import Store

CACHE_FILE = "dict_cache.json"
RECENT_FILE = "dict_recent.json"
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
        "phrase": {"type": "STRING"},
    },
    "required": ["lemma", "pos", "meaning_ko", "context_ko", "phrase"],
}

EXPLAIN_PROMPT = (
    "You are a compact English-Korean learner's dictionary. The user hovered over an English word or phrase "
    "in a conversation. Return JSON: lemma = dictionary form (e.g. went → go; keep phrases as phrases), "
    "pos = part of speech in English (noun, verb, adjective, adverb, phrase, phrasal verb, idiom, ...), "
    "meaning_ko = the most common Korean meaning in a few words, context_ko = one short Korean sentence "
    "explaining what it means IN THIS SENTENCE, stage = colloquial, slang or idiom if it is one, else null.\n"
    "phrase: if the hovered single word is part of a multi-word expression that works as one unit IN THIS "
    "SENTENCE (e.g. have to, going to, look forward to, a lot of, as well as, figure out, give up, by the way), "
    "copy that whole expression exactly as it appears in the sentence (same words, same order) and make lemma, "
    "pos, meaning_ko and context_ko describe the whole expression (lemma = its dictionary form: had to → have to). "
    "Otherwise phrase = \"\" (empty). Do not make up phrases from words that merely sit next to each other."
)

_SCOPE = {"type": "STRING", "enum": ["ok", "caution", "avoid"]}
ENTRY_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "found": {"type": "BOOLEAN"},
        "headword": {"type": "STRING"},
        "pos": {"type": "STRING"},
        "stage": {"type": "STRING", "enum": ["colloquial", "slang", "idiom"], "nullable": True},
        "usage_scope": {"type": "OBJECT", "properties": {"friend": _SCOPE, "work": _SCOPE, "formal": _SCOPE},
                        "required": ["friend", "work", "formal"]},
        "senses": {"type": "ARRAY", "items": {
            "type": "OBJECT",
            "properties": {"meaning_ko": {"type": "STRING"}, "example_en": {"type": "STRING"},
                           "example_ko": {"type": "STRING"}},
            "required": ["meaning_ko", "example_en", "example_ko"]}},
        "common_mistake": {"type": "OBJECT", "nullable": True,
                           "properties": {"wrong": {"type": "STRING"}, "right": {"type": "STRING"}},
                           "required": ["wrong", "right"]},
        "similar": {"type": "ARRAY", "items": {
            "type": "OBJECT", "properties": {"text": {"type": "STRING"}, "meaning_ko": {"type": "STRING"}},
            "required": ["text", "meaning_ko"]}},
    },
    "required": ["found", "headword", "pos", "usage_scope", "senses", "similar"],
}
ENTRY_PROMPT = (
    "You are an English-Korean learner's dictionary for a Korean adult learning conversational English. "
    "Look up the English word or phrase. Return JSON: found = false if it is not real English. headword = the "
    "dictionary form. pos = part of speech in English (noun, verb, adjective, adverb, phrase, phrasal verb, "
    "idiom, interjection ...). stage = colloquial, slang or idiom if it is one, else null. usage_scope: is it "
    "fine (ok), risky (caution) or wrong (avoid) with friends, at work/in emails, and in formal documents. "
    "senses = the 1-3 most common meanings, each with a short Korean meaning, a natural everyday English "
    "example and its natural Korean translation. common_mistake = a typical Korean learner's mistake with it "
    "(wrong → right), or null. similar = up to 3 similar expressions with short Korean meanings."
)

KO_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "options": {"type": "ARRAY", "items": {
            "type": "OBJECT",
            "properties": {"text": {"type": "STRING"}, "situation": {"type": "STRING"},
                           "desc_ko": {"type": "STRING"}, "example_en": {"type": "STRING"},
                           "natural": {"type": "BOOLEAN"},
                           "stage": {"type": "STRING", "enum": ["colloquial", "slang", "idiom"], "nullable": True}},
            "required": ["text", "situation", "desc_ko", "example_en", "natural"]}},
        "practice_ko": {"type": "STRING"},
    },
    "required": ["options", "practice_ko"],
}
KO_PROMPT = (
    "The user is Korean and wants to say something in natural English. Given the Korean expression, return "
    "2-3 English expressions for DIFFERENT situations. For each: text = the expression, situation = a very "
    "short Korean label (e.g. 일상, 비즈니스, 예약), desc_ko = when to use it in a few Korean words, "
    "example_en = a natural example sentence, natural = true only for the single most common choice, stage = "
    "colloquial, slang or idiom if it is one, else null. practice_ko = one short Korean task asking the user to "
    "use the most natural expression with an AI friend (e.g. 'AI 친구와 주말 약속을 잡아 보세요')."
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
            part = c.setdefault(section, {})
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
        if k in c and ("phrase" in c[k] or " " in text or llm is None):   # 묶음 표현을 보기 전 캐시는 다시 묻는다
            return c[k]
        if llm is None:
            return None
        try:
            data = llm.generate_json(EXPLAIN_PROMPT, [("user", f"Word: {text}\nSentence: {sentence}")],
                                     EXPLAIN_SCHEMA)
        except LLMError:
            return c.get(k)
        out = {"lemma": str(data.get("lemma") or text), "pos": str(data.get("pos") or ""),
               "meaning_ko": str(data.get("meaning_ko") or ""), "context_ko": str(data.get("context_ko") or ""),
               "stage": data.get("stage") if data.get("stage") in ("colloquial", "slang", "idiom") else None,
               "phrase": phrase_in(str(data.get("phrase") or ""), text, sentence)}
        self._put("ctx", k, out)
        return out

    def entry(self, llm: LLM | None, text: str) -> dict:
        """사전 화면(영한) 한 항목. AI가 없으면 Free Dictionary의 영어 뜻만."""
        text = " ".join((text or "").split()).strip(" .,!?;:\"'")
        k = _key(text)
        c = self._cache().get("entry", {})
        data = c.get(k)
        if data is None and llm is not None:
            try:
                raw = llm.generate_json(ENTRY_PROMPT, [("user", text)], ENTRY_SCHEMA)
            except LLMError as exc:
                raw, err = None, exc.message_ko
            else:
                err = None
            if raw is not None:
                data = _clean_entry(raw, text)
                self._put("entry", k, data)
            else:
                data = {"error": err}
        head = (data or {}).get("headword") or text
        free = self.free(head) if len(head.split()) == 1 else None
        out = {"query": text, "headword": head, "ipa": (free or {}).get("ipa", ""), "definitions":
               (free or {}).get("meanings", [])[:3], "ai": bool(data and data.get("senses"))}
        if data and "error" not in data:
            out.update({k2: v for k2, v in data.items() if k2 != "headword"})
            out["pos_ko"] = POS_KO.get(out.get("pos", "").lower(), out.get("pos", ""))
        else:
            out.update({"found": bool(free), "senses": [], "similar": [], "common_mistake": None, "stage": None,
                        "usage_scope": None, "pos": (free or {}).get("meanings", [{}])[0].get("pos", "") if free
                        and free.get("meanings") else ""})
            out["pos_ko"] = POS_KO.get(out["pos"].lower(), out["pos"])
            if data and data.get("error"):
                out["ai_error"] = data["error"]
        return out

    def ko_to_en(self, llm: LLM | None, query: str) -> dict:
        query = " ".join((query or "").split())
        k = _key(query)
        hit = self._cache().get("ko", {}).get(k)
        if hit:
            return hit
        if llm is None:
            return {"error": "한영 사전은 AI 연결이 필요해요. 설정에서 Gemini API 키를 넣어 주세요."}
        try:
            raw = llm.generate_json(KO_PROMPT, [("user", query)], KO_SCHEMA)
        except LLMError as exc:
            return {"error": exc.message_ko, "retry": True}
        opts = []
        for o in raw.get("options") or []:
            if isinstance(o, dict) and str(o.get("text") or "").strip():
                opts.append({"text": str(o["text"]).strip(), "situation": str(o.get("situation") or ""),
                             "desc_ko": str(o.get("desc_ko") or ""), "example_en": str(o.get("example_en") or ""),
                             "natural": bool(o.get("natural")),
                             "stage": o.get("stage") if o.get("stage") in ("colloquial", "slang", "idiom") else None})
        if opts and not any(o["natural"] for o in opts):
            opts[0]["natural"] = True
        out = {"query": query, "options": opts[:3], "practice_ko": str(raw.get("practice_ko") or "")}
        if opts:
            self._put("ko", k, out)
        return out

    # 최근 검색: [{q, dir}] 최근 것이 앞
    def recent(self) -> list[dict]:
        r = self.store.load_json(RECENT_FILE, [])
        return [x for x in r if isinstance(x, dict) and x.get("q")] if isinstance(r, list) else []

    def add_recent(self, q: str, direction: str) -> None:
        q = " ".join((q or "").split())
        if not q:
            return
        with _lock:
            r = [x for x in self.recent() if x["q"].lower() != q.lower()]
            self.store.save_json(RECENT_FILE, ([{"q": q, "dir": direction}] + r)[:rules.DICT_RECENT_MAX])

    def lookup(self, llm: LLM | None, text: str, sentence: str = "") -> dict:
        """화면용 한 덩어리. 구(여러 단어)는 Free Dictionary가 거의 없어서 Gemini 설명만 쓴다."""
        text = " ".join((text or "").split()).strip(" .,!?;:\"'")
        ctx = self.explain(llm, text, sentence)
        phrase = (ctx or {}).get("phrase") or ""
        if phrase:   # have to처럼 묶어서 봐야 하는 표현이면 단어 대신 표현 전체를 보여 준다
            text = phrase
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
            "phrase": phrase,
        }


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower().replace("\u2019", "'"))


def phrase_in(phrase: str, word: str, sentence: str) -> str:
    """AI가 준 묶음 표현을 믿을 수 있을 때만 돌려준다: 두 단어 이상, 고른 단어를 품고, 문장에 그대로 있을 것."""
    p, w, sent = _tokens(phrase), _tokens(word), _tokens(sentence)
    if len(p) < 2 or len(w) != 1 or w[0] not in p:
        return ""
    if not any(sent[i:i + len(p)] == p for i in range(len(sent) - len(p) + 1)):
        return ""
    return " ".join(phrase.split()).strip(" .,!?;:\"'")


def _clean_entry(raw: dict, text: str) -> dict:
    scope = raw.get("usage_scope") if isinstance(raw.get("usage_scope"), dict) else {}
    senses = [{"meaning_ko": str(x.get("meaning_ko") or ""), "example_en": str(x.get("example_en") or ""),
               "example_ko": str(x.get("example_ko") or "")}
              for x in raw.get("senses") or [] if isinstance(x, dict) and x.get("meaning_ko")][:3]
    cm = raw.get("common_mistake")
    return {
        "found": bool(raw.get("found", True)) and bool(senses),
        "headword": str(raw.get("headword") or text),
        "pos": str(raw.get("pos") or ""),
        "stage": raw.get("stage") if raw.get("stage") in ("colloquial", "slang", "idiom") else None,
        "usage_scope": {k: scope.get(k) if scope.get(k) in ("ok", "caution", "avoid") else "ok"
                        for k in ("friend", "work", "formal")},
        "senses": senses,
        "common_mistake": {"wrong": str(cm["wrong"]), "right": str(cm["right"])}
        if isinstance(cm, dict) and cm.get("wrong") and cm.get("right") else None,
        "similar": [{"text": str(x["text"]), "meaning_ko": str(x.get("meaning_ko") or "")}
                    for x in raw.get("similar") or [] if isinstance(x, dict) and x.get("text")][:3],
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
