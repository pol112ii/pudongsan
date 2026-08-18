"""더블클릭하면 뜨는 작은 창(tkinter).

tkinter 는 파이썬에 기본 포함되어 있어 따로 설치할 것이 없습니다.
설치되지 않은 환경에서는 cli.py 가 콘솔 모드로 자동 전환합니다.
"""

from __future__ import annotations

import datetime as _dt
import queue
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk

from . import __app_name__, __version__
from .api import ENDPOINTS, ApiError, OdcloudClient
from .app import open_folder, open_path, run
from .config import Config, output_dir
from .regions import DEFAULT_REGIONS

PORTAL_URL = "https://www.data.go.kr/data/15098547/openapi.do"
APPLYHOME_URL = "https://www.applyhome.co.kr"


class App:
    def __init__(self, root: tk.Tk, config: Config):
        self.root = root
        self.config = config
        self.queue: "queue.Queue[tuple[str, object]]" = queue.Queue()
        self.worker: threading.Thread | None = None

        root.title(f"{__app_name__} v{__version__} - 수도권 청약 정보")
        root.geometry("880x760")
        root.minsize(780, 640)

        self.key_var = tk.StringVar(value=config.service_key)
        self.keyword_var = tk.StringVar(value=config.keyword)
        self.days_var = tk.StringVar(value=str(config.since_days))
        self.region_vars = {
            name: tk.BooleanVar(value=name in config.regions) for name in DEFAULT_REGIONS
        }
        self.kind_vars = {
            key: tk.BooleanVar(value=key in config.kinds) for key in ENDPOINTS
        }
        self.include_closed_var = tk.BooleanVar(value=config.include_closed)
        self.house_types_var = tk.BooleanVar(value=config.fetch_house_types)
        self.open_after_var = tk.BooleanVar(value=config.open_after)
        self.status_var = tk.StringVar(value="준비됨")

        self._build()
        self._log_intro()
        self.root.after(120, self._drain_queue)

    # -- 화면 ---------------------------------------------------------------

    def _build(self) -> None:
        outer = ttk.Frame(self.root, padding=12)
        outer.pack(fill="both", expand=True)

        title = ttk.Label(
            outer,
            text="서울 · 경기 · 인천 청약 정보를 모아 메모장과 블로그 초안으로 만듭니다.",
            font=("맑은 고딕", 11, "bold"),
        )
        title.pack(anchor="w", pady=(0, 10))

        # 인증키
        key_frame = ttk.LabelFrame(outer, text=" 1. 공공데이터포털 인증키 ", padding=10)
        key_frame.pack(fill="x", pady=(0, 8))
        row = ttk.Frame(key_frame)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=self.key_var, show="•").pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(row, text="키 확인", width=9, command=self.on_check_key).pack(
            side="left", padx=(6, 0)
        )
        ttk.Button(row, text="발급 받기", width=9, command=self.on_open_portal).pack(
            side="left", padx=(4, 0)
        )
        ttk.Label(
            key_frame,
            text="키가 없으면 예시(데모) 데이터로 동작합니다. 키는 이 폴더의 설정.json 에 저장됩니다.",
            foreground="#666",
        ).pack(anchor="w", pady=(6, 0))

        # 조건
        cond = ttk.LabelFrame(outer, text=" 2. 수집 조건 ", padding=10)
        cond.pack(fill="x", pady=(0, 8))

        region_row = ttk.Frame(cond)
        region_row.pack(fill="x")
        ttk.Label(region_row, text="지역", width=8).pack(side="left")
        for name, var in self.region_vars.items():
            ttk.Checkbutton(region_row, text=name, variable=var).pack(side="left", padx=(0, 12))

        kind_row = ttk.Frame(cond)
        kind_row.pack(fill="x", pady=(6, 0))
        ttk.Label(kind_row, text="유형", width=8).pack(side="left")
        for key, var in self.kind_vars.items():
            label = {"APT": "APT 분양", "무순위": "무순위(줍줍)",
                     "오피스텔": "오피스텔·도시형", "공공지원민간임대": "공공지원민간임대"}.get(key, key)
            ttk.Checkbutton(kind_row, text=label, variable=var).pack(side="left", padx=(0, 12))

        option_row = ttk.Frame(cond)
        option_row.pack(fill="x", pady=(6, 0))
        ttk.Label(option_row, text="기간", width=8).pack(side="left")
        ttk.Spinbox(
            option_row, from_=7, to=730, increment=30, width=6, textvariable=self.days_var
        ).pack(side="left")
        ttk.Label(option_row, text="일 이내 공고").pack(side="left", padx=(4, 16))
        ttk.Checkbutton(
            option_row, text="마감된 공고도 포함", variable=self.include_closed_var
        ).pack(side="left", padx=(0, 12))
        ttk.Checkbutton(
            option_row, text="분양가까지 조회", variable=self.house_types_var
        ).pack(side="left", padx=(0, 12))
        ttk.Checkbutton(
            option_row, text="끝나면 메모장 열기", variable=self.open_after_var
        ).pack(side="left")

        # 검색어
        search = ttk.LabelFrame(outer, text=" 3. 검색어 (블로그 제목처럼 넣으세요) ", padding=10)
        search.pack(fill="x", pady=(0, 8))
        search_row = ttk.Frame(search)
        search_row.pack(fill="x")
        entry = ttk.Entry(search_row, textvariable=self.keyword_var, font=("맑은 고딕", 11))
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<Return>", lambda _event: self.on_run())
        self.run_button = ttk.Button(
            search_row, text="청약정보 만들기", width=16, command=self.on_run
        )
        self.run_button.pack(side="left", padx=(6, 0))
        ttk.Label(
            search,
            text="예) 반포 래미안   ·   송도   ·   판교   ·   비우면 수도권 전체",
            foreground="#666",
        ).pack(anchor="w", pady=(6, 0))

        # 진행 상황
        log_frame = ttk.LabelFrame(outer, text=" 진행 상황 ", padding=6)
        log_frame.pack(fill="both", expand=True)
        self.log_box = scrolledtext.ScrolledText(
            log_frame, height=12, wrap="word", font=("Consolas", 10)
        )
        self.log_box.pack(fill="both", expand=True)
        self.log_box.configure(state="disabled")

        bottom = ttk.Frame(outer)
        bottom.pack(fill="x", pady=(8, 0))
        ttk.Label(bottom, textvariable=self.status_var, foreground="#2f6fed").pack(side="left")
        ttk.Button(bottom, text="청약홈 열기", command=lambda: webbrowser.open(APPLYHOME_URL)).pack(
            side="right"
        )
        ttk.Button(bottom, text="결과 폴더 열기", command=self.on_open_folder).pack(
            side="right", padx=(0, 6)
        )

    def _log_intro(self) -> None:
        self.log("수도권(서울·경기·인천) 청약 공고를 모읍니다.")
        self.log(f"결과 저장 위치: {output_dir()}")
        if not self.config.has_key:
            self.log("")
            self.log("※ 인증키가 없어 지금은 예시(데모) 데이터로 동작합니다.")
            self.log("   위의 [발급 받기] 버튼 -> 활용신청 -> 발급된 키를 붙여넣으세요.")

    # -- 로그 ---------------------------------------------------------------

    def log(self, message: str) -> None:
        self.log_box.configure(state="normal")
        self.log_box.insert("end", message + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _drain_queue(self) -> None:
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == "log":
                    self.log(str(payload))
                elif kind == "status":
                    self.status_var.set(str(payload))
                elif kind == "done":
                    self._on_done(payload)
                elif kind == "error":
                    self._on_error(str(payload))
        except queue.Empty:
            pass
        self.root.after(120, self._drain_queue)

    # -- 동작 ---------------------------------------------------------------

    def _collect_config(self) -> Config:
        config = self.config
        config.service_key = self.key_var.get().strip()
        config.keyword = self.keyword_var.get().strip()
        config.regions = [n for n, v in self.region_vars.items() if v.get()] or list(DEFAULT_REGIONS)
        config.kinds = [k for k, v in self.kind_vars.items() if v.get()] or ["APT"]
        try:
            config.since_days = max(1, int(self.days_var.get()))
        except ValueError:
            config.since_days = 120
            self.days_var.set("120")
        config.include_closed = self.include_closed_var.get()
        config.fetch_house_types = self.house_types_var.get()
        config.open_after = self.open_after_var.get()
        return config

    def _busy(self, busy: bool) -> None:
        self.run_button.configure(state="disabled" if busy else "normal")

    def on_open_portal(self) -> None:
        webbrowser.open(PORTAL_URL)
        self.log("브라우저에서 공공데이터포털을 열었습니다. '활용신청' 후 인증키를 복사해 오세요.")

    def on_open_folder(self) -> None:
        folder = output_dir()
        if not open_folder(folder):
            messagebox.showinfo(__app_name__, f"결과 폴더:\n{folder}")

    def on_check_key(self) -> None:
        key = self.key_var.get().strip()
        if not key:
            messagebox.showwarning(__app_name__, "인증키를 먼저 입력해 주세요.")
            return
        self._busy(True)
        self.status_var.set("인증키 확인 중...")

        def work() -> None:
            ok, message = OdcloudClient(key).check_key()
            self.queue.put(("log", ("[정상] " if ok else "[실패] ") + message))
            self.queue.put(("status", "인증키 정상" if ok else "인증키 확인 실패"))
            self.queue.put(("done", None))

        self._start(work)

    def on_run(self) -> None:
        if self.worker is not None and self.worker.is_alive():
            return
        config = self._collect_config()
        try:
            config.save()
        except OSError as exc:
            self.log(f"설정을 저장하지 못했습니다: {exc}")

        self._busy(True)
        self.status_var.set("수집 중...")
        self.log("")
        self.log("=" * 54)
        self.log(f"{_dt.datetime.now():%Y-%m-%d %H:%M:%S} 수집 시작")

        keyword = config.keyword

        def work() -> None:
            try:
                output = run(
                    config,
                    keyword=keyword,
                    log=lambda message: self.queue.put(("log", message)),
                )
            except ApiError as exc:
                self.queue.put(("error", str(exc)))
                return
            except Exception as exc:  # pragma: no cover - 예상치 못한 오류도 창에 보여 준다
                self.queue.put(("error", f"예상치 못한 오류: {exc}"))
                return
            self.queue.put(("done", output))

        self._start(work)

    def _start(self, work) -> None:
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _on_done(self, output) -> None:
        self._busy(False)
        if output is None:
            return
        today = _dt.date.today()
        self.log("")
        self.log(f"조건에 맞는 공고 {len(output.notices)}건")
        for index, notice in enumerate(output.notices[:20], 1):
            self.log(f"  {index:2d}. [{notice.status(today)}] {notice.region} {notice.name}")
        if len(output.notices) > 20:
            self.log(f"  … 외 {len(output.notices) - 20}건")
        if output.post is not None:
            self.log("")
            self.log("블로그 제목 후보:")
            for index, title in enumerate(output.post.titles, 1):
                self.log(f"  {index}. {title}")
        self.log("")
        for path in output.files:
            self.log(f"저장됨: {path}")
        for warning in output.warnings:
            self.log(f"※ {warning}")
        self.status_var.set(f"완료 - {len(output.notices)}건")

        if self.open_after_var.get() and output.summary_path:
            if not open_path(Path(output.summary_path)):
                open_folder(output_dir())

    def _on_error(self, message: str) -> None:
        self._busy(False)
        self.status_var.set("오류")
        self.log("")
        self.log("[오류] " + message)
        messagebox.showerror(__app_name__, message)


def launch(config: Config | None = None) -> None:
    config = config or Config.load()
    root = tk.Tk()
    try:
        root.call("tk", "scaling", 1.2)
    except tk.TclError:
        pass
    App(root, config)
    root.mainloop()
