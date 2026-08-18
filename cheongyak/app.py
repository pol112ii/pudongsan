"""수집 -> 검색 -> 파일 저장 -> 메모장 열기 까지의 전체 실행 흐름."""

from __future__ import annotations

import datetime as _dt
import os
import platform
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .api import OdcloudClient
from .blogpost import BlogPost, build_post
from .collector import CollectResult, Collector
from .config import Config, output_dir
from .models import Notice
from .report import build_csv, build_summary
from .search import search


@dataclass
class RunOutput:
    result: CollectResult
    notices: list[Notice] = field(default_factory=list)
    post: BlogPost | None = None
    files: list[Path] = field(default_factory=list)
    keyword: str = ""
    loose_search: bool = False

    @property
    def summary_path(self) -> Path | None:
        return next((p for p in self.files if p.name.startswith("청약정보")), None)

    @property
    def warnings(self) -> list[str]:
        return self.result.warnings


def make_client(config: Config, log: Callable[[str], None]) -> OdcloudClient | None:
    """인증키가 있으면 API 클라이언트, 없으면 None(=데모 모드)."""
    if not config.has_key:
        return None
    return OdcloudClient(config.service_key, log=log)


def run(
    config: Config,
    *,
    keyword: str | None = None,
    log: Callable[[str], None] | None = None,
    today: _dt.date | None = None,
    force_demo: bool = False,
    write_files: bool = True,
    out_dir: Path | None = None,
) -> RunOutput:
    log = log or (lambda _m: None)
    today = today or _dt.date.today()
    keyword = config.keyword if keyword is None else keyword
    keyword = (keyword or "").strip()

    client = None if force_demo else make_client(config, log)
    if client is None and not force_demo:
        log("인증키가 없어 예시(데모) 데이터로 실행합니다.")

    log("청약 공고를 수집합니다...")
    collector = Collector(client, config, log=log, today=today)
    result = collector.collect()
    log(f"수집 완료: {len(result.notices)}건")

    notices, loose = search(result.notices, keyword)
    if keyword:
        log(f"'{keyword}' 검색 결과: {len(notices)}건" + (" (느슨한 검색)" if loose else ""))

    post = build_post(notices, keyword=keyword, today=today, regions=config.regions)

    output = RunOutput(
        result=result, notices=notices, post=post, keyword=keyword, loose_search=loose
    )
    if write_files:
        output.files = _write_files(output, config, today, out_dir or output_dir())
        for path in output.files:
            log(f"저장: {path.name}")
    return output


def _write_files(
    output: RunOutput, config: Config, today: _dt.date, folder: Path
) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    stamp = today.strftime("%Y%m%d")
    files: list[Path] = []

    summary = build_summary(
        output.result,
        config,
        keyword=output.keyword,
        loose_search=output.loose_search,
        today=today,
    )
    summary_path = folder / f"청약정보_{stamp}.txt"
    # 메모장이 한글을 깨뜨리지 않도록 BOM 을 붙이고 윈도우 줄바꿈을 씁니다.
    summary_path.write_text(summary, encoding="utf-8-sig", newline="\r\n")
    files.append(summary_path)

    csv_path = folder / f"청약정보_{stamp}.csv"
    csv_path.write_text(
        build_csv(output.notices, today), encoding="utf-8-sig", newline=""
    )
    files.append(csv_path)

    if output.post is not None:
        stem = output.post.filename_stem
        md_path = folder / f"{stem}_{stamp}.md"
        md_path.write_text(_markdown_with_titles(output.post), encoding="utf-8")
        files.append(md_path)

        html_path = folder / f"{stem}_{stamp}.html"
        html_path.write_text(_html_document(output.post), encoding="utf-8")
        files.append(html_path)
    return files


def _markdown_with_titles(post: BlogPost) -> str:
    header = ["<!-- 제목 후보 (마음에 드는 것을 골라 쓰세요) -->"]
    header += [f"<!--   {index}. {title} -->" for index, title in enumerate(post.titles, 1)]
    header.append("")
    return "\n".join(header) + post.markdown


def _html_document(post: BlogPost) -> str:
    from html import escape

    titles = "".join(f"<li>{escape(t)}</li>" for t in post.titles)
    return (
        "<!doctype html><html lang=\"ko\"><head><meta charset=\"utf-8\">"
        f"<title>{escape(post.title)}</title>"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        "</head><body style=\"margin:24px;background:#fff;\">"
        "<div style=\"max-width:760px;margin:0 auto 24px;padding:12px 16px;"
        "border:1px dashed #bbb;border-radius:8px;background:#fafbfc;"
        "font-family:'Malgun Gothic','맑은 고딕',sans-serif;font-size:13px;color:#555;\">"
        "<b>제목 후보</b><ol style=\"margin:8px 0 0;padding-left:20px;\">"
        f"{titles}</ol>"
        "<p style=\"margin:10px 0 0;\">아래 본문을 드래그해서 복사한 뒤 블로그 편집기에 붙여넣으세요.</p>"
        "</div>"
        f"{post.html}"
        "</body></html>\n"
    )


# ---------------------------------------------------------------------------
# 파일 열기
# ---------------------------------------------------------------------------

def open_path(path: Path) -> bool:
    """메모장(또는 OS 기본 프로그램)으로 파일을 연다."""
    path = Path(path)
    if not path.exists():
        return False
    system = platform.system()
    try:
        if system == "Windows":
            if path.suffix.lower() == ".txt":
                try:
                    subprocess.Popen(["notepad.exe", str(path)])
                    return True
                except OSError:
                    pass
            os.startfile(str(path))  # type: ignore[attr-defined]
            return True
        if system == "Darwin":
            subprocess.Popen(["open", str(path)])
            return True
        subprocess.Popen(
            ["xdg-open", str(path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def open_folder(path: Path) -> bool:
    path = Path(path)
    folder = path if path.is_dir() else path.parent
    system = platform.system()
    try:
        if system == "Windows":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        elif system == "Darwin":
            subprocess.Popen(["open", str(folder)])
        else:
            subprocess.Popen(
                ["xdg-open", str(folder)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def is_windows() -> bool:
    return platform.system() == "Windows"


def pause_if_console() -> None:
    """더블클릭으로 실행했을 때 창이 바로 닫히지 않도록."""
    if not sys.stdin or not sys.stdin.isatty():
        return
    try:
        input("\n창을 닫으려면 Enter 를 누르세요... ")
    except (EOFError, KeyboardInterrupt):
        pass
