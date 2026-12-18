"""앱이 함께 쓰는 서비스 묶음(저장소, 설정, AI). 화면 기술(customtkinter, 웹)과 상관없이 쓴다."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from talk.config import SETTINGS_PATH, Settings
from talk.llm import LLM
from talk.store import Store


@dataclass
class Services:
    store: Store
    settings: Settings
    llm_factory: Callable[[Settings], LLM]
    speech_enabled: bool = True
    settings_path: Path = field(default=SETTINGS_PATH)
    run_startup: bool = True


class LLMCache:
    """설정(키·모델)이 바뀌면 새로 만들고, 그대로면 연결을 재사용한다."""

    def __init__(self, services: Services):
        self.services = services
        self._key = None
        self._llm = None

    def get(self) -> LLM:
        s = self.services.settings
        key = (id(self.services.llm_factory), s.api_key, s.model)
        if self._key != key:
            self._llm, self._key = self.services.llm_factory(s), key
        return self._llm
