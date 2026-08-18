"""공공데이터포털(odcloud) 청약홈 오픈 API 호출기.

표준 라이브러리(urllib)만 사용합니다.

발급키 주의:
  data.go.kr 마이페이지에는 '일반 인증키(Encoding)'과 '일반 인증키(Decoding)'
  두 가지가 보입니다. 둘 중 아무거나 넣어도 되도록, 이미 URL 인코딩된 키는
  그대로 쓰고 아니면 여기서 인코딩합니다.
"""

from __future__ import annotations

import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Iterator

BASE_URL = "https://api.odcloud.kr/api"

#: 수집 대상 서비스. (유형이름, 상세조회 경로, 주택형별 경로 또는 None)
ENDPOINTS: dict[str, dict[str, Any]] = {
    "APT": {
        "label": "APT 분양(민영·국민)",
        "detail": "ApplyhomeInfoDetailSvc/v1/getAPTLttotPblancDetail",
        "model": "ApplyhomeInfoDetailSvc/v1/getAPTLttotPblancMdl",
        "default_on": True,
    },
    "무순위": {
        "label": "무순위·취소후재공급(줍줍)",
        "detail": "ApplyhomeInfoDetailSvc/v1/getRemndrLttotPblancDetail",
        "model": "ApplyhomeInfoDetailSvc/v1/getRemndrLttotPblancMdl",
        "default_on": True,
    },
    "오피스텔": {
        "label": "오피스텔·도시형·생활숙박·민간임대",
        "detail": "ApplyhomeInfoDetailSvc/v1/getUrbtyOfctlLttotPblancDetail",
        "model": "ApplyhomeInfoDetailSvc/v1/getUrbtyOfctlLttotPblancMdl",
        "default_on": True,
    },
    "공공지원민간임대": {
        "label": "공공지원 민간임대",
        "detail": "ApplyhomeInfoDetailSvc/v1/getPblPvtRentLttotPblancDetail",
        "model": "ApplyhomeInfoDetailSvc/v1/getPblPvtRentLttotPblancMdl",
        "default_on": False,
    },
}

#: 청약 경쟁률(참고용). 없거나 권한이 없으면 조용히 건너뜁니다.
COMPETITION_PATH = "ApplyhomeInfoCmpetRtSvc/v1/getAPTLttotPblancCmpet"

_ENCODED_KEY_RE = re.compile(r"%[0-9A-Fa-f]{2}")
_AUTH_ERRORS = (
    "SERVICE_KEY_IS_NOT_REGISTERED",
    "SERVICE ACCESS DENIED",
    "UNREGISTERED",
    "NOT_REGISTERED",
    "APPLICATION_ERROR",
    "INVALID_REQUEST_PARAMETER",
)
_QUOTA_ERRORS = (
    "LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS",
    "LIMITED NUMBER OF SERVICE REQUESTS",
    "DEADLINE_HAS_EXPIRED",
)


class ApiError(RuntimeError):
    """사용자에게 그대로 보여줄 수 있는 한국어 메시지를 담은 오류."""

    def __init__(self, message: str, *, hint: str = "", status: int | None = None):
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.status = status

    def __str__(self) -> str:  # pragma: no cover - 표시용
        return self.message + (f"\n  ▶ {self.hint}" if self.hint else "")


def normalize_service_key(raw_key: str) -> str:
    """이미 인코딩된 키는 그대로, 디코딩 키는 URL 인코딩해서 돌려준다."""
    key = (raw_key or "").strip().strip('"').strip("'")
    if not key:
        return ""
    if _ENCODED_KEY_RE.search(key):
        return key
    return urllib.parse.quote(key, safe="")


class OdcloudClient:
    """odcloud REST API 호출 (페이지 자동 순회 + 재시도)."""

    def __init__(
        self,
        service_key: str,
        *,
        base_url: str = BASE_URL,
        timeout: float = 20.0,
        retries: int = 4,
        per_page: int = 500,
        page_limit: int = 40,
        log: Callable[[str], None] | None = None,
    ):
        self.service_key = normalize_service_key(service_key)
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.retries = max(1, retries)
        self.per_page = max(1, min(per_page, 1000))
        self.page_limit = max(1, page_limit)
        self.log = log or (lambda _msg: None)
        self._ssl_context = ssl.create_default_context()

    # -- 저수준 -------------------------------------------------------------

    def _build_url(self, path: str, params: dict[str, Any]) -> str:
        query = urllib.parse.urlencode(
            {k: v for k, v in params.items() if v not in (None, "")},
            doseq=True,
        )
        # serviceKey 는 이미 인코딩된 형태이므로 urlencode 를 거치지 않는다.
        return f"{self.base_url}/{path.lstrip('/')}?serviceKey={self.service_key}&{query}"

    def request(self, path: str, params: dict[str, Any] | None = None) -> dict:
        """한 페이지를 가져온다. 실패하면 ApiError."""
        if not self.service_key:
            raise ApiError(
                "인증키(serviceKey)가 비어 있습니다.",
                hint="공공데이터포털에서 발급받은 키를 설정에 넣어 주세요.",
            )
        url = self._build_url(path, params or {})
        last_error: Exception | None = None

        for attempt in range(self.retries):
            if attempt:
                delay = 2 ** attempt
                self.log(f"    재시도 {attempt}/{self.retries - 1} ... {delay}초 대기")
                time.sleep(delay)
            try:
                request = urllib.request.Request(
                    url,
                    headers={
                        "Accept": "application/json",
                        "User-Agent": "cheongyak-note/1.0 (+public data portal client)",
                    },
                )
                with urllib.request.urlopen(
                    request, timeout=self.timeout, context=self._ssl_context
                ) as response:
                    body = response.read().decode("utf-8", errors="replace")
                return self._parse_body(body, status=200)
            except urllib.error.HTTPError as exc:
                body = ""
                try:
                    body = exc.read().decode("utf-8", errors="replace")
                except Exception:  # pragma: no cover - 본문이 없을 수 있음
                    pass
                if exc.code in (401, 403):
                    raise self._auth_error(body, exc.code) from exc
                if exc.code == 429:
                    raise ApiError(
                        "호출 한도를 초과했습니다(429).",
                        hint="공공데이터포털 기본 트래픽은 하루 10,000건입니다. 내일 다시 시도하거나 증량 신청하세요.",
                        status=429,
                    ) from exc
                if 400 <= exc.code < 500:
                    raise self._auth_error(body, exc.code) from exc
                last_error = exc  # 5xx 는 재시도
            except (urllib.error.URLError, TimeoutError, ssl.SSLError, OSError) as exc:
                last_error = exc

        raise ApiError(
            f"API 서버에 연결하지 못했습니다: {last_error}",
            hint="인터넷 연결, 방화벽, 회사 프록시 설정을 확인해 주세요.",
        )

    def _auth_error(self, body: str, status: int) -> ApiError:
        upper = body.upper()
        for token in _QUOTA_ERRORS:
            if token in upper:
                return ApiError(
                    "오늘 사용할 수 있는 호출 횟수를 모두 썼습니다.",
                    hint="공공데이터포털 > 마이페이지 > 활용신청에서 트래픽 증량을 요청할 수 있습니다.",
                    status=status,
                )
        for token in _AUTH_ERRORS:
            if token in upper:
                return ApiError(
                    "인증키가 올바르지 않거나 아직 승인되지 않았습니다.",
                    hint=(
                        "① 공공데이터포털에서 '한국부동산원_청약홈 분양정보 조회 서비스' 활용신청을 했는지, "
                        "② 키를 발급받은 뒤 반영까지 최대 1시간 걸릴 수 있다는 점을 확인해 주세요."
                    ),
                    status=status,
                )
        snippet = re.sub(r"\s+", " ", body)[:200]
        return ApiError(
            f"API가 오류를 돌려주었습니다 (HTTP {status}).",
            hint=snippet or "응답 본문이 비어 있습니다.",
            status=status,
        )

    def _parse_body(self, body: str, status: int) -> dict:
        text = body.strip()
        if text.startswith("<"):
            # 인증 오류는 JSON 이 아니라 XML 로 오는 경우가 있다.
            raise self._auth_error(text, status)
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ApiError(
                "API 응답을 해석하지 못했습니다.",
                hint=re.sub(r"\s+", " ", text)[:200],
            ) from exc
        if isinstance(payload, dict) and "data" not in payload:
            message = str(payload.get("msg") or payload.get("message") or "")
            if message:
                raise self._auth_error(message, status)
        return payload if isinstance(payload, dict) else {"data": payload}

    # -- 고수준 -------------------------------------------------------------

    def iter_rows(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        max_records: int | None = None,
    ) -> Iterator[dict]:
        """페이지를 끝까지(또는 max_records 까지) 돌면서 레코드를 흘려보낸다."""
        fetched = 0
        for page in range(1, self.page_limit + 1):
            page_params = dict(params or {})
            page_params.update({"page": page, "perPage": self.per_page, "returnType": "JSON"})
            payload = self.request(path, page_params)
            rows = payload.get("data") or []
            if not isinstance(rows, list):
                rows = []
            self.log(f"    page {page}: {len(rows)}건")
            for row in rows:
                if isinstance(row, dict):
                    yield row
                    fetched += 1
                    if max_records is not None and fetched >= max_records:
                        return
            total = payload.get("totalCount") or payload.get("matchCount")
            if len(rows) < self.per_page:
                return
            if isinstance(total, int) and page * self.per_page >= total:
                return

    def fetch_rows(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        max_records: int | None = None,
    ) -> list[dict]:
        return list(self.iter_rows(path, params, max_records=max_records))

    def check_key(self) -> tuple[bool, str]:
        """인증키가 살아 있는지 1건만 불러서 확인한다.

        사용자가 버튼을 누르고 기다리는 상황이라, 재시도와 대기 시간을
        평소보다 짧게 잡아 빨리 결과를 알려 준다.
        """
        saved = (self.retries, self.timeout)
        self.retries, self.timeout = 2, min(self.timeout, 10.0)
        try:
            payload = self.request(
                ENDPOINTS["APT"]["detail"], {"page": 1, "perPage": 1, "returnType": "JSON"}
            )
        except ApiError as exc:
            return False, str(exc)
        finally:
            self.retries, self.timeout = saved
        count = payload.get("totalCount") or payload.get("matchCount") or 0
        return True, f"인증키 정상 (전체 공고 {count:,}건 조회 가능)"


def date_condition(field: str, since: str) -> dict[str, str]:
    """odcloud 서버측 필터. 지원하지 않는 필드면 호출부가 무시하고 재시도한다."""
    return {f"cond[{field}::GTE]": since}
