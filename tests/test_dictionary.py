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
