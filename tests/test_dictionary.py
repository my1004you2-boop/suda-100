"""미니 사전: Free Dictionary 응답 정리, Gemini 문맥 뜻, 캐시."""

from talk.dictionary import Dictionary, parse_free
from talk.llm import FakeLLM, LLMError
from talk.store import Store

RAW = [{"word": "go", "phonetic": "/ɡoʊ/", "meanings": [
    {"partOfSpeech": "verb", "definitions": [{"definition": "To move from one place to another.", "example": "Go!"}]}]}]
CTX = {"lemma": "go", "pos": "verb", "meaning_ko": "가다", "context_ko": "어제 어딘가에 갔다는 뜻이에요.", "stage": None}


def test_parse_free():
    e = parse_free(RAW)
    assert e == {"word": "go", "ipa": "/ɡoʊ/", "meanings": [
        {"pos": "verb", "definition": "To move from one place to another.", "example": "Go!"}]}
    assert parse_free({"title": "No Definitions Found"}) is None


def test_lookup_uses_lemma_and_caches(tmp_path):
    calls = []
    d = Dictionary(Store(tmp_path), fetch=lambda w: calls.append(w) or parse_free(RAW))
    llm = FakeLLM([CTX])
    out = d.lookup(llm, "went", "I went there yesterday.")
    assert out["lemma"] == "go" and out["pos_ko"] == "동사" and out["ipa"] == "/ɡoʊ/"
    assert out["meaning_ko"] == "가다" and out["found"]
    assert calls == ["go"]
    again = Dictionary(Store(tmp_path), fetch=lambda w: 1 / 0).lookup(FakeLLM([]), "went", "I went there yesterday.")
    assert again["meaning_ko"] == "가다" and again["ipa"] == "/ɡoʊ/"


def test_offline_and_no_key(tmp_path):
    def offline(w):
        raise OSError("down")
    d = Dictionary(Store(tmp_path), fetch=offline)
    out = d.lookup(FakeLLM([LLMError("x")]), "word", "")
    assert out["found"] is False
    out = d.lookup(None, "word", "")
    assert out["found"] is False


def test_phrase_skips_free_dictionary(tmp_path):
    d = Dictionary(Store(tmp_path), fetch=lambda w: 1 / 0)
    out = d.lookup(FakeLLM([{**CTX, "lemma": "figure out", "pos": "phrasal verb"}]), "figure out", "s")
    assert out["pos_ko"] == "구동사" and out["definitions"] == []


ENTRY = {"found": True, "headword": "follow up on", "pos": "phrasal verb", "stage": "colloquial",
         "usage_scope": {"friend": "ok", "work": "ok", "formal": "weird"},
         "senses": [{"meaning_ko": "후속 조치하다", "example_en": "I'll follow up on it.", "example_ko": "이어서 챙길게요."}],
         "common_mistake": {"wrong": "follow up the schedule", "right": "follow up on the schedule"},
         "similar": [{"text": "check in on", "meaning_ko": "확인하다"}]}


def test_entry_with_ai_and_cache(tmp_path):
    d = Dictionary(Store(tmp_path), fetch=lambda w: 1 / 0)
    out = d.entry(FakeLLM([ENTRY]), "follow up on")
    assert out["found"] and out["pos_ko"] == "구동사" and out["usage_scope"]["formal"] == "ok"
    assert out["common_mistake"]["right"] == "follow up on the schedule"
    assert Dictionary(Store(tmp_path), fetch=lambda w: 1 / 0).entry(FakeLLM([]), "Follow up on")["senses"]


def test_entry_without_key_uses_free_dictionary(tmp_path):
    out = Dictionary(Store(tmp_path), fetch=lambda w: parse_free(RAW)).entry(None, "go")
    assert out["found"] and out["ipa"] == "/ɡoʊ/" and out["senses"] == [] and out["definitions"]


def test_entry_ai_error_is_reported(tmp_path):
    out = Dictionary(Store(tmp_path), fetch=lambda w: None).entry(FakeLLM([LLMError("연결 안 됨")]), "zzz")
    assert not out["found"] and out["ai_error"] == "연결 안 됨"


def test_ko_to_en(tmp_path):
    d = Dictionary(Store(tmp_path))
    assert d.ko_to_en(None, "약속을 잡다")["error"]
    raw = {"options": [{"text": "make plans", "situation": "일상", "desc_ko": "친구와 약속", "example_en": "Let's make plans.",
                        "natural": False}, {"text": "", "situation": "", "desc_ko": "", "example_en": "", "natural": False}],
           "practice_ko": "AI 친구와 약속을 잡아 보세요"}
    out = d.ko_to_en(FakeLLM([raw]), "약속을 잡다")
    assert [o["text"] for o in out["options"]] == ["make plans"] and out["options"][0]["natural"]
    assert d.ko_to_en(FakeLLM([]), "약속을  잡다") == out


def test_recent_searches(tmp_path):
    d = Dictionary(Store(tmp_path))
    for q in ["a", "b", "A"]:
        d.add_recent(q, "en")
    assert [x["q"] for x in d.recent()] == ["A", "b"]
    for i in range(20):
        d.add_recent(f"w{i}", "ko")
    assert len(d.recent()) == 8


def test_hover_word_in_phrase_shows_whole_phrase(tmp_path):
    d = Dictionary(Store(tmp_path), fetch=lambda w: 1 / 0)
    ctx = {"lemma": "have to", "pos": "phrase", "meaning_ko": "~해야 한다", "context_ko": "가야 한다는 뜻",
           "stage": None, "phrase": "had to"}
    out = d.lookup(FakeLLM([ctx]), "to", "I had to go home early.")
    assert out["phrase"] == "had to" and out["text"] == "had to" and out["lemma"] == "have to"
    assert out["definitions"] == []   # 구는 Free Dictionary를 부르지 않는다


def test_phrase_must_be_in_sentence_and_contain_word(tmp_path):
    from talk.dictionary import phrase_in
    assert phrase_in("have to", "have", "You have to try it.") == "have to"
    assert phrase_in("Look forward to", "forward", "I look forward to it!") == "Look forward to"
    assert phrase_in("have to", "go", "You have to go.") == ""        # 고른 단어가 없음
    assert phrase_in("got to", "got", "You have to go.") == ""         # 문장에 없음
    assert phrase_in("have", "have", "I have it.") == ""              # 한 단어
    d = Dictionary(Store(tmp_path), fetch=lambda w: None)
    out = d.lookup(FakeLLM([{**CTX, "phrase": "made up words"}]), "went", "I went there.")
    assert out["phrase"] == "" and out["text"] == "went"


def test_old_cache_without_phrase_is_asked_again(tmp_path):
    store = Store(tmp_path)
    Dictionary(store, fetch=lambda w: None).lookup(FakeLLM([CTX]), "have", "You have to go.")
    cache = store.load_json("dict_cache.json", {})
    for v in cache["ctx"].values():
        v.pop("phrase")
    store.save_json("dict_cache.json", cache)
    ctx = {**CTX, "lemma": "have to", "phrase": "have to"}
    out = Dictionary(store, fetch=lambda w: None).lookup(FakeLLM([ctx]), "have", "You have to go.")
    assert out["phrase"] == "have to"
    # AI가 안 되면 옛 캐시라도 쓴다
    cache = store.load_json("dict_cache.json", {})
    for v in cache["ctx"].values():
        v.pop("phrase")
    store.save_json("dict_cache.json", cache)
    out = Dictionary(store, fetch=lambda w: None).lookup(FakeLLM([LLMError("x")]), "have", "You have to go.")
    assert out["meaning_ko"] == "가다" and out["phrase"] == ""
