"""청약 공고 수집 파이프라인.

유형별 상세 조회 -> 수도권 필터 -> 기간 필터 -> 주택형(분양가) 보강 -> 경쟁률 보강.
API 스펙이 조금 달라도 멈추지 않도록, 실패한 단계는 경고로 남기고 계속 진행합니다.
"""

from __future__ import annotations

import datetime as _dt
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .api import COMPETITION_PATH, ENDPOINTS, ApiError, OdcloudClient
from .config import Config
from .models import (
    STATUS_CLOSED,
    CompetitionRow,
    HouseType,
    Notice,
)

DEMO_FILE = Path(__file__).resolve().parent / "data" / "demo.json"

#: 이 수를 넘으면 주택형을 공고별로 조회하지 않고 한 번에 받아 묶습니다.
BULK_MODEL_THRESHOLD = 60


@dataclass
class CollectResult:
    notices: list[Notice] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    demo: bool = False

    def add_warning(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)


class Collector:
    def __init__(
        self,
        client: OdcloudClient | None,
        config: Config,
        *,
        log: Callable[[str], None] | None = None,
        today: _dt.date | None = None,
    ):
        self.client = client
        self.config = config
        self.log = log or (lambda _m: None)
        self.today = today or _dt.date.today()

    # -- 진입점 -------------------------------------------------------------

    def collect(self) -> CollectResult:
        result = CollectResult()
        if self.client is None:
            return self.collect_demo()

        seen: dict[str, Notice] = {}
        for kind in self.config.kinds:
            endpoint = ENDPOINTS.get(kind)
            if not endpoint:
                result.add_warning(f"알 수 없는 공고 유형이라 건너뜁니다: {kind}")
                continue
            self.log(f"  [{kind}] {endpoint['label']} 조회 중...")
            try:
                rows = self._fetch_detail(endpoint["detail"])
            except ApiError as exc:
                result.add_warning(f"[{kind}] 조회 실패 - {exc.message}")
                continue

            kept = 0
            for raw in rows:
                notice = Notice.from_raw(raw, kind)
                if not self._keep(notice):
                    continue
                existing = seen.get(notice.key)
                if existing is None:
                    seen[notice.key] = notice
                    kept += 1
            self.log(f"  [{kind}] 전체 {len(rows)}건 중 조건에 맞는 {kept}건")
            result.stats[kind] = {"fetched": len(rows), "kept": kept}

        notices = sorted(seen.values(), key=_sort_key)
        result.notices = notices

        if self.config.fetch_house_types and notices:
            self._enrich_house_types(notices, result)
        if notices:
            self._enrich_competition(notices, result)

        result.stats["total"] = len(notices)
        return result

    def collect_demo(self) -> CollectResult:
        """인증키 없이도 화면과 출력물을 확인할 수 있는 예시 데이터."""
        result = CollectResult(demo=True)
        result.add_warning(
            "예시(데모) 데이터로 실행했습니다. 실제 공고를 보려면 인증키를 설정하세요."
        )
        payload = json.loads(DEMO_FILE.read_text(encoding="utf-8"))
        # 예시 데이터가 언제 열어도 '요즘 공고'처럼 보이도록 날짜를 오늘 기준으로 옮긴다.
        anchor = _dt.date.fromisoformat(payload.get("anchor", self.today.isoformat()))
        payload = _shift_dates(payload, self.today - anchor)
        for item in payload.get("notices", []):
            notice = Notice.from_raw(item["detail"], item.get("kind", "APT"))
            notice.house_types = [HouseType.from_raw(m) for m in item.get("models", [])]
            notice.competition = [CompetitionRow.from_raw(c) for c in item.get("competition", [])]
            result.notices.append(notice)
        result.notices = [n for n in result.notices if n.region in self.config.regions]
        result.notices.sort(key=_sort_key)
        result.stats["total"] = len(result.notices)
        return result

    # -- 단계별 -------------------------------------------------------------

    def _fetch_detail(self, path: str) -> list[dict]:
        """모집공고일 기준 서버측 필터를 먼저 시도하고, 거부되면 전체를 받는다."""
        since = (self.today - _dt.timedelta(days=self.config.since_days)).isoformat()
        assert self.client is not None
        try:
            rows = self.client.fetch_rows(
                path,
                {"cond[RCRIT_PBLANC_DE::GTE]": since},
                max_records=self.config.max_records,
            )
            if rows:
                return rows
            self.log("    기간 필터 결과가 비어 있어 전체 조회로 다시 시도합니다.")
        except ApiError as exc:
            self.log(f"    서버측 기간 필터를 쓸 수 없어 전체 조회로 전환합니다 ({exc.message})")
        return self.client.fetch_rows(path, max_records=self.config.max_records)

    def _keep(self, notice: Notice) -> bool:
        if notice.region not in self.config.regions:
            return False
        if not notice.name:
            return False

        cutoff = self.today - _dt.timedelta(days=self.config.since_days)
        recent_notice = notice.notice_date is not None and notice.notice_date >= cutoff
        upcoming = notice.last_receipt is not None and notice.last_receipt >= self.today
        result_pending = notice.winner_date is not None and notice.winner_date >= self.today

        if not (recent_notice or upcoming or result_pending):
            return False
        if not self.config.include_closed and notice.status(self.today) == STATUS_CLOSED:
            # 최근 공고이고 당첨자발표가 아직이면 남겨 둔다.
            if not result_pending:
                return False
        return True

    def _enrich_house_types(self, notices: list[Notice], result: CollectResult) -> None:
        assert self.client is not None
        by_kind: dict[str, list[Notice]] = {}
        for notice in notices:
            by_kind.setdefault(notice.kind, []).append(notice)

        for kind, group in by_kind.items():
            model_path = (ENDPOINTS.get(kind) or {}).get("model")
            if not model_path:
                continue
            self.log(f"  [{kind}] 주택형·분양가 {len(group)}건 보강 중...")
            if len(group) > BULK_MODEL_THRESHOLD:
                self._models_bulk(model_path, group, kind, result)
            else:
                self._models_per_notice(model_path, group, kind, result)

    def _models_per_notice(
        self, model_path: str, group: list[Notice], kind: str, result: CollectResult
    ) -> None:
        assert self.client is not None
        failures = 0
        for notice in group:
            if not notice.house_manage_no:
                continue
            try:
                rows = self.client.fetch_rows(
                    model_path,
                    {"cond[HOUSE_MANAGE_NO::EQ]": notice.house_manage_no},
                    max_records=300,
                )
            except ApiError as exc:
                failures += 1
                if failures == 1:
                    result.add_warning(f"[{kind}] 주택형 정보를 못 받아 왔습니다 - {exc.message}")
                if failures >= 3:
                    self.log("    주택형 조회를 중단하고 계속 진행합니다.")
                    return
                continue
            notice.house_types = [HouseType.from_raw(row) for row in _same_notice(rows, notice)]

    def _models_bulk(
        self, model_path: str, group: list[Notice], kind: str, result: CollectResult
    ) -> None:
        assert self.client is not None
        wanted = {n.house_manage_no: n for n in group if n.house_manage_no}
        try:
            rows = self.client.fetch_rows(model_path, max_records=self.config.max_records * 5)
        except ApiError as exc:
            result.add_warning(f"[{kind}] 주택형 정보를 못 받아 왔습니다 - {exc.message}")
            return
        for row in rows:
            manage_no = str(row.get("HOUSE_MANAGE_NO", "")).strip()
            notice = wanted.get(manage_no)
            if notice is not None:
                notice.house_types.append(HouseType.from_raw(row))

    def _enrich_competition(self, notices: list[Notice], result: CollectResult) -> None:
        """접수가 끝난 공고만 경쟁률을 조회한다 (호출 수 절약)."""
        assert self.client is not None
        targets = [
            n for n in notices
            if n.kind == "APT" and n.last_receipt is not None and n.last_receipt < self.today
        ]
        if not targets:
            return
        self.log(f"  경쟁률 {len(targets)}건 조회 중...")
        failures = 0
        for notice in targets:
            if not notice.house_manage_no:
                continue
            try:
                rows = self.client.fetch_rows(
                    COMPETITION_PATH,
                    {"cond[HOUSE_MANAGE_NO::EQ]": notice.house_manage_no},
                    max_records=300,
                )
            except ApiError as exc:
                failures += 1
                if failures == 1:
                    result.add_warning(
                        "경쟁률 정보는 가져오지 못했습니다(선택 항목). "
                        f"'청약접수 경쟁률' API 활용신청이 필요할 수 있습니다 - {exc.message}"
                    )
                if failures >= 2:
                    return
                continue
            notice.competition = [CompetitionRow.from_raw(row) for row in rows]


_ISO_DATE_RE = __import__("re").compile(r"^\d{4}-\d{2}-\d{2}$")


def _shift_dates(node, delta: _dt.timedelta):
    """중첩된 dict/list 안의 YYYY-MM-DD 문자열을 delta 만큼 민다."""
    if isinstance(node, dict):
        return {k: _shift_dates(v, delta) for k, v in node.items()}
    if isinstance(node, list):
        return [_shift_dates(v, delta) for v in node]
    if isinstance(node, str) and _ISO_DATE_RE.match(node):
        try:
            return (_dt.date.fromisoformat(node) + delta).isoformat()
        except ValueError:
            return node
    return node


def _same_notice(rows: list[dict], notice: Notice) -> list[dict]:
    """공고번호가 함께 오면 그 공고의 행만 남긴다 (없으면 전부 사용)."""
    if not notice.pblanc_no:
        return rows
    matched = [r for r in rows if str(r.get("PBLANC_NO", "")).strip() == notice.pblanc_no]
    return matched or rows


def _sort_key(notice: Notice):
    """접수가 임박한 순 -> 최근 공고 순."""
    receipt = notice.first_receipt
    notice_date = notice.notice_date
    return (
        receipt is None,
        receipt or _dt.date(2100, 1, 1),
        -(notice_date.toordinal() if notice_date else 0),
        notice.name,
    )
