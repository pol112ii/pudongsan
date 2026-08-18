"""설정 파일(설정.json) 읽기/쓰기와 결과 폴더 위치."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .regions import DEFAULT_REGIONS

CONFIG_FILENAME = "설정.json"
OUTPUT_DIRNAME = "청약결과"
ENV_KEY = "CHEONGYAK_SERVICE_KEY"


def app_dir() -> Path:
    """실행 파일(또는 소스)이 있는 폴더. 설정과 결과가 여기에 쌓입니다."""
    if getattr(sys, "frozen", False):  # PyInstaller 로 만든 .exe
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def config_path() -> Path:
    return app_dir() / CONFIG_FILENAME


def output_dir() -> Path:
    path = app_dir() / OUTPUT_DIRNAME
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class Config:
    """사용자 설정."""

    service_key: str = ""
    #: 수집할 지역 (서울/경기/인천)
    regions: list[str] = field(default_factory=lambda: list(DEFAULT_REGIONS))
    #: 수집할 공고 유형 (api.ENDPOINTS 의 키)
    kinds: list[str] = field(default_factory=lambda: ["APT", "무순위", "오피스텔"])
    #: 최근 며칠 안에 '모집공고'가 났거나 앞으로 접수하는 건만 모을지
    since_days: int = 120
    #: 이미 접수가 끝난 공고도 포함할지
    include_closed: bool = False
    #: 주택형(평형)·분양가까지 함께 받아올지 (API 호출이 공고당 1회 늘어남)
    fetch_house_types: bool = True
    #: 기본 검색어 (예: "반포 래미안"). 비우면 전체.
    keyword: str = ""
    #: 결과 파일을 만든 뒤 메모장으로 열지
    open_after: bool = True
    #: 유형별 최대 수집 건수 (안전장치)
    max_records: int = 3000

    # -- 저장/불러오기 ------------------------------------------------------

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        path = path or config_path()
        config = cls()
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                data = {}
            if isinstance(data, dict):
                known = {f for f in cls().__dict__}
                for key, value in data.items():
                    if key in known and value is not None:
                        setattr(config, key, value)
        env_key = os.environ.get(ENV_KEY, "").strip()
        if env_key:
            config.service_key = env_key
        config.regions = [r for r in config.regions if r in DEFAULT_REGIONS] or list(DEFAULT_REGIONS)
        config.kinds = [k for k in config.kinds if k] or ["APT"]
        config.since_days = max(1, int(config.since_days or 120))
        config.max_records = max(50, int(config.max_records or 3000))
        return config

    def save(self, path: Path | None = None) -> Path:
        path = path or config_path()
        path.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return path

    @property
    def has_key(self) -> bool:
        return bool((self.service_key or "").strip())
