# 청약노트 (Cheongyak Note)

수도권(**서울 · 경기 · 인천**) 청약 공고를 모아
**메모장 요약본**과 **블로그 글 초안**을 자동으로 만들어 주는 데스크톱 프로그램입니다.

- 자료 출처: 공공데이터포털(data.go.kr) — 한국부동산원 청약홈 오픈 API
- 설치할 패키지 없음: **파이썬 표준 라이브러리만** 사용
- 실행: `청약정보_실행.bat` **더블클릭** → 창이 뜸 → 결과가 메모장으로 열림

👉 **처음 쓰신다면 [사용설명서.md](사용설명서.md) 를 보세요.** (설치부터 블로그 업로드까지)

---

## 무엇을 만들어 주나요

`청약결과` 폴더에 네 개의 파일이 생깁니다.

| 파일 | 내용 |
| --- | --- |
| `청약정보_날짜.txt` | 한눈에 보기 → 30일 청약 캘린더 → 공고별 상세 (메모장으로 자동 열림) |
| `청약정보_날짜.csv` | 엑셀에서 바로 열리는 표 (BOM 포함) |
| `블로그_단지명_날짜.md` | 블로그 초안 — 마크다운 |
| `블로그_단지명_날짜.html` | 블로그 초안 — 네이버/티스토리 편집기에 붙여넣는 HTML |

블로그 초안에는 제목 후보, 도입 문단, 요약·일정·분양가·경쟁률 표,
청약 체크리스트, 추천 대상, 마무리 문단, 해시태그, 출처·면책 문구가 들어갑니다.

## 검색어는 블로그 제목처럼

```
반포 래미안        → 두 단어가 모두 들어간 단지 (→ 단지 집중 분석 글)
송도               → 송도 지역 전체
판교 -오피스텔      → 판교인데 오피스텔은 제외
(비워 두기)        → 수도권 전체       (→ 이번 달 총정리 글)
```

`청약`·`분양`·`정보` 같은 꼬리말은 자동으로 무시하므로 `반포 래미안 청약` 이라고 넣어도 됩니다.
정확히 일치하는 공고가 없으면 느슨한 검색으로 한 번 더 찾습니다.

## 빠른 실행

```bash
python -m cheongyak                    # 창(GUI) 모드
python -m cheongyak --demo --console   # 인증키 없이 예시 데이터로
python -m cheongyak --key 발급받은키     # 인증키 저장
python -m cheongyak --check-key        # 인증키 유효성 확인
python -m cheongyak --selftest         # 자체 점검 (16개 항목)
python -m cheongyak --console 반포 래미안
```

인증키는 공공데이터포털에서 **무료**로 즉시 발급됩니다
(`한국부동산원_청약홈 분양정보 조회 서비스` → 활용신청, 기본 하루 10,000건).
Encoding/Decoding 키 어느 쪽을 넣어도 프로그램이 알아서 처리합니다.

## 사용하는 오픈 API

| 유형 | 엔드포인트 |
| --- | --- |
| APT 분양 | `ApplyhomeInfoDetailSvc/v1/getAPTLttotPblancDetail` |
| 무순위·취소후재공급 | `ApplyhomeInfoDetailSvc/v1/getRemndrLttotPblancDetail` |
| 오피스텔·도시형·생숙·민간임대 | `ApplyhomeInfoDetailSvc/v1/getUrbtyOfctlLttotPblancDetail` |
| 공공지원 민간임대 | `ApplyhomeInfoDetailSvc/v1/getPblPvtRentLttotPblancDetail` |
| 주택형·분양가 | 위 각 항목의 `...Mdl` |
| 청약 경쟁률(선택) | `ApplyhomeInfoCmpetRtSvc/v1/getAPTLttotPblancCmpet` |

기본 주소는 `https://api.odcloud.kr/api` 입니다.

### 컬럼 이름이 바뀌어도 버티도록

공공 API는 유형마다 컬럼 이름이 조금씩 다르고 가끔 항목이 추가됩니다.
그래서 **'논리 항목 하나 = 후보 컬럼 여러 개'** 로 두고 먼저 찾히는 값을 사용하며,
모르는 컬럼이 와도 프로그램이 멈추지 않고 원본을 `raw` 에 보관합니다.
실제 컬럼 이름이 궁금하면:

```bash
python -m cheongyak --dump-fields
```

또한 서버측 기간 필터(`cond[RCRIT_PBLANC_DE::GTE]`)가 거부되면
자동으로 전체 조회로 전환합니다.

## 폴더 구조

```
cheongyak/
├── api.py          공공데이터 API 호출 (페이지 순회 · 재시도 · 오류 한국어 안내)
├── models.py       공고/주택형/경쟁률 정규화 (날짜·금액·세대수 변환)
├── regions.py      수도권 판별과 '관심지역' 태깅
├── search.py       '반포 래미안' 식 검색어 처리
├── collector.py    수집 파이프라인 (+ 예시 데이터)
├── report.py       메모장 요약본 · 엑셀 CSV
├── blogpost.py     블로그 초안 (Markdown → 붙여넣기용 HTML)
├── korean.py       은/는 · 이/가 조사 자동 선택
├── textwidth.py    한글 폭 계산 (메모장 표 정렬)
├── gui.py          tkinter 창
├── cli.py          명령줄 · 대화형 콘솔
├── app.py          수집→저장→메모장 열기 흐름
└── selftest.py     자체 점검 (가짜 API 서버 포함)
```

## 점검

```bash
python -m cheongyak --selftest              # 사용자용 점검 16항목
python -m unittest discover -s tests -v     # 개발자용 단위 테스트 36개
```

자체 점검은 인터넷 없이 돌아갑니다. API 통신 부분은 로컬에 잠깐 띄우는
가짜 HTTP 서버로 **페이지 자동 넘김 / 잘못된 인증키 / 호출 한도 초과 /
서버측 필터 거부 시 자동 전환**까지 실제로 확인합니다.

## 실행파일(.exe) 만들기

윈도우에서 `실행파일_만들기.bat` 을 더블클릭하면
`dist\청약노트.exe` 파일 하나가 만들어집니다. 파이썬이 없는 PC에 복사해서 써도 됩니다.

## 알아 두실 점

- **청약 접수 기능은 없습니다.** 청약 신청은 공동인증서·금융인증서 본인확인이 필요해
  오픈 API도 조회만 제공합니다. 접수는 [청약홈](https://www.applyhome.co.kr)에서 하세요.
- LH·SH 자체 공급 중 일부는 청약홈 API에 포함되지 않습니다.
- 일정·분양가는 공고 변경으로 달라질 수 있으니 최종 확인은 모집공고문 원문으로 하세요.
