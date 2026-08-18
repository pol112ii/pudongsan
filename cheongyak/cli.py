"""명령줄 실행과, 더블클릭했을 때의 대화형 콘솔 모드."""

from __future__ import annotations

import argparse
import datetime as _dt
import sys
from pathlib import Path

from . import __app_name__, __version__
from .api import ENDPOINTS, ApiError, OdcloudClient
from .app import open_folder, open_path, pause_if_console, run
from .config import Config, config_path, output_dir
from .regions import DEFAULT_REGIONS

BANNER = f"""
==============================================================
  {__app_name__} v{__version__}  -  수도권 청약 정보 수집기
  서울 · 경기 · 인천 청약 공고를 모아 메모장과 블로그 초안으로
==============================================================
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="청약노트",
        description="수도권(서울·경기·인천) 청약 정보를 모아 요약본과 블로그 초안을 만듭니다.",
    )
    parser.add_argument("검색어", nargs="*", help="예: 반포 래미안  (생략하면 전체)")
    parser.add_argument("--key", help="공공데이터포털 인증키를 저장합니다")
    parser.add_argument("--check-key", action="store_true", help="인증키가 유효한지 확인만 합니다")
    parser.add_argument("--regions", help="수집 지역 (예: 서울,경기)")
    parser.add_argument("--kinds", help=f"공고 유형 (예: {','.join(ENDPOINTS)})")
    parser.add_argument("--days", type=int, help="최근 며칠 안의 공고까지 볼지 (기본 120)")
    parser.add_argument("--include-closed", action="store_true", help="접수가 끝난 공고도 포함")
    parser.add_argument("--no-house-types", action="store_true", help="주택형·분양가 조회를 건너뜁니다(빠름)")
    parser.add_argument("--out", help="결과를 저장할 폴더")
    parser.add_argument("--no-open", action="store_true", help="다 만든 뒤 메모장을 열지 않습니다")
    parser.add_argument("--demo", action="store_true", help="인증키 없이 예시 데이터로 실행")
    parser.add_argument("--gui", action="store_true", help="창(GUI) 모드로 실행")
    parser.add_argument("--console", action="store_true", help="창 없이 콘솔로 실행")
    parser.add_argument("--selftest", action="store_true", help="프로그램 자체 점검을 실행")
    parser.add_argument("--dump-fields", action="store_true",
                        help="API가 실제로 주는 컬럼 이름을 확인합니다(문제 해결용)")
    parser.add_argument("--version", action="version", version=f"{__app_name__} {__version__}")
    return parser


def apply_args(config: Config, args: argparse.Namespace) -> Config:
    if args.key:
        config.service_key = args.key.strip()
    if args.regions:
        wanted = [r.strip() for r in args.regions.replace("/", ",").split(",") if r.strip()]
        config.regions = [r for r in wanted if r in DEFAULT_REGIONS] or list(DEFAULT_REGIONS)
    if args.kinds:
        wanted = [k.strip() for k in args.kinds.replace("/", ",").split(",") if k.strip()]
        config.kinds = [k for k in wanted if k in ENDPOINTS] or config.kinds
    if args.days:
        config.since_days = max(1, args.days)
    if args.include_closed:
        config.include_closed = True
    if args.no_house_types:
        config.fetch_house_types = False
    if args.no_open:
        config.open_after = False
    return config


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(argv)

    if args.selftest:
        from .selftest import main as selftest_main

        return selftest_main()

    config = apply_args(Config.load(), args)
    if args.key:
        config.save()
        print(f"인증키를 저장했습니다 -> {config_path()}")

    if args.check_key:
        return _check_key(config)

    if args.dump_fields:
        return _dump_fields(config)

    keyword = " ".join(args.검색어).strip()

    # 인자가 하나도 없이 실행됐다면(= 아이콘 더블클릭) 창 모드를 먼저 시도한다.
    wants_gui = args.gui or (not argv and not args.console)
    if wants_gui and not args.console:
        launched = _try_gui(config)
        if launched:
            return 0
        if args.gui:
            print("창 모드를 열 수 없어 콘솔 모드로 진행합니다.\n")

    if not argv:
        return interactive(config)
    return run_once(config, keyword, args)


def _try_gui(config: Config) -> bool:
    try:
        from .gui import launch
    except Exception:  # pragma: no cover - tkinter 미설치 환경
        return False
    try:
        launch(config)
        return True
    except Exception as exc:  # pragma: no cover
        print(f"창 모드를 열지 못했습니다: {exc}")
        return False


def _check_key(config: Config) -> int:
    if not config.has_key:
        print("인증키가 설정되어 있지 않습니다.")
        print(f"  청약노트 --key 발급받은키   형태로 저장하거나, {config_path()} 를 편집하세요.")
        return 1
    print("인증키를 확인하는 중...")
    ok, message = OdcloudClient(config.service_key).check_key()
    print(("[정상] " if ok else "[실패] ") + message)
    return 0 if ok else 1


def _dump_fields(config: Config) -> int:
    """API 응답의 실제 컬럼 이름을 보여 준다 (스펙이 바뀌었을 때 확인용)."""
    if not config.has_key:
        print("인증키가 필요합니다. 청약노트 --key 발급받은키")
        return 1
    client = OdcloudClient(config.service_key, retries=2, timeout=15)
    succeeded = 0
    for kind, endpoint in ENDPOINTS.items():
        for role in ("detail", "model"):
            path = endpoint.get(role)
            if not path:
                continue
            print(f"\n=== {kind} / {role} : {path}")
            try:
                payload = client.request(path, {"page": 1, "perPage": 1, "returnType": "JSON"})
            except ApiError as exc:
                print(f"  실패: {exc}")
                continue
            rows = payload.get("data") or []
            if not rows:
                print("  (데이터 없음)")
                continue
            succeeded += 1
            for key, value in rows[0].items():
                print(f"  {key:<34} = {value}")
    if not succeeded:
        print("\n한 곳도 조회하지 못했습니다. 인증키와 인터넷 연결을 확인해 주세요.")
        return 1
    return 0


def run_once(config: Config, keyword: str, args: argparse.Namespace) -> int:
    out_dir = Path(args.out) if args.out else output_dir()
    try:
        output = run(
            config,
            keyword=keyword,
            log=print,
            force_demo=args.demo,
            out_dir=out_dir,
        )
    except ApiError as exc:
        print("\n[오류] " + str(exc))
        return 2

    print()
    _print_result(output, out_dir)
    if config.open_after and output.summary_path:
        open_path(output.summary_path)
    return 0


def _print_result(output, out_dir: Path) -> None:
    today = _dt.date.today()
    print(f"조건에 맞는 공고 {len(output.notices)}건")
    for index, notice in enumerate(output.notices[:15], 1):
        print(f"  {index:2d}. [{notice.status(today)}] {notice.region} {notice.name}")
    if len(output.notices) > 15:
        print(f"  … 외 {len(output.notices) - 15}건")
    if output.post:
        print(f"\n블로그 제목 추천: {output.post.title}")
    print(f"\n결과 폴더: {out_dir}")
    for path in output.files:
        print(f"  - {path.name}")
    for warning in output.warnings:
        print(f"\n※ {warning}")


# ---------------------------------------------------------------------------
# 더블클릭 -> 대화형 콘솔
# ---------------------------------------------------------------------------

def interactive(config: Config) -> int:
    print(BANNER)
    if not config.has_key:
        print("아직 인증키가 없습니다. 지금은 예시(데모) 데이터로 보여 드립니다.")
        print("실제 공고를 보려면 공공데이터포털에서 인증키를 발급받아 아래에 붙여넣으세요.")
        print("  (그냥 Enter 를 누르면 데모로 진행합니다)")
        entered = _ask("인증키")
        if entered:
            config.service_key = entered
            config.save()
            print("인증키를 저장했습니다.\n")

    print("검색어를 넣으면 그 단지만 정리합니다. (예: 반포 래미안)")
    print("그냥 Enter 를 누르면 수도권 전체 공고를 정리합니다.")
    keyword = _ask("검색어")

    print()
    try:
        output = run(config, keyword=keyword, log=print, force_demo=not config.has_key)
    except ApiError as exc:
        print("\n[오류] " + str(exc))
        pause_if_console()
        return 2

    print()
    _print_result(output, output_dir())
    if output.summary_path:
        opened = open_path(output.summary_path)
        if not opened:
            open_folder(output_dir())
    pause_if_console()
    return 0


def _ask(label: str) -> str:
    try:
        return input(f"{label} > ").strip()
    except (EOFError, KeyboardInterrupt):
        return ""
