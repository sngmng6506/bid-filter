# bid-filter

공공 동산 공매의 최저입찰가와 보수적인 중고 재판매 가치를 비교하는 개인용 CLI.
자동 입찰·결제는 하지 않는다.

## 시작

Python 3.11 이상. 평가 엔진은 표준 라이브러리만 사용한다.

```bash
python -m unittest discover -s tests -v
python -m bid_filter screen examples/demo.json --as-of 2026-12-19T12:00:00+09:00 --all
```

예제는 완전히 가상인 데이터다.

## 1. 공매 수집

공공데이터포털에서 [동산 목록](https://www.data.go.kr/data/15157232/openapi.do)과
[동산 상세](https://www.data.go.kr/data/15157245/openapi.do) 활용신청 후
환경변수 `ONBID_SERVICE_KEY`에 발급받은 키를 등록한다. 키를 저장소에 커밋하지 않는다.

```bash
python -m bid_filter collect --region 경기도 --budget 500000 --pages 5 > lots.json
python -m bid_filter detail 물건관리번호 --condition 공매조건번호
```

지역 옵션을 생략하면 서울특별시·경기도·인천광역시를 모두 조회한다.
`--region`은 반복 지정할 수 있다. `--pages`는 지역별 페이지 수 제한이다.

목록 API operation과 응답 필드명은 [공공데이터포털 명세](https://www.data.go.kr/data/15157232/openapi.do)
및 [외부 공개 API 메타데이터](https://labs.ai.bigvalue.co.kr/data/d/15157232)를 비교해 보정했다.
다만 실제 인증키를 사용한 호출 및 응답 검증은 아직 수행하지 않았다.
필요하면 `ONBID_LIST_PATH`로 operation을 변경한다.

수집 결과는 조회시각, 지역별 총 건수, 페이지 수, 중복·누락 경고, 원본 레코드를 보존한다.
`truncated=true`이면 일부만 수집했거나 무결성 확인에 실패했음을 의미한다.
최저입찰가 비공개/단가 입찰/가격 기준 없음은 자동 평가하지 않는다.
온비드 API의 진행 상태가 0002이고 현재 입찰 기간에 해당하며,
스냅샷이 24시간 이내이고 일괄입찰 여부가 N인 경우에만 가격 평가를 허용한다
(다른 사람의 입찰가가 아니라 표시된 최저입찰가를 사용).

실제 API 원본 JSON을 보관했다면 인증키 없이 재현 가능한 방식으로 가져올 수 있다.

```bash
python -m bid_filter import-onbid examples/onbid_list_fixture.json --observed-at 2026-12-19T12:00:00+09:00 > data.json
```

위 fixture는 공개 필드 명세를 참고해 만든 **가상 응답**이다.
온비드 API에서 실제로 수신한 응답이 아니다.

## 2. AI 시세 리서치 (선택)

```bash
pip install -r requirements-ai.txt
# OPENAI_API_KEY 및 OPENAI_MODEL (web_search 지원 모델) 환경변수 설정
python -m bid_filter research lots.json '물건관리번호:공매조건번호'
```

AI는 동일 모델의 시세 근거와 URL을 조사한다. 출력은 검토 전 자료이며 가격 엔진으로
자동 전달되지 않는다. 각 원문에서 모델·상태·수량·날짜·가격·거래 형태를 확인한 뒤
검증된 lot 및 비교 자료를 examples/demo.json과 같은 형식으로 입력한다.
판매 희망가를 체결가로 간주하지 않는다.

## 3. 필터링

```bash
python -m bid_filter screen reviewed.json
python -m bid_filter screen reviewed.json --all
```

기본 조건: 서울·경기·인천, 총 구매 관련 비용 포함 50만원, 최소 이익 5만원,
보수 판매가 대비 이익률 25%, 90일 내 검토된 동일 모델 비교 사례 최소 3개.
판매 희망가는 20% 차감하고, 보정 단가의 낮은 경험적 분위수에 일괄 수량 및
검토자가 정한 재판매 계수를 곱한다. 이는 검증되지 않은 보수적 정책값이지
실제 거래가격이나 수익 보장이 아니다.

reviewed=true는 사람이 원문을 직접 확인했다는 의미다.
매물에 review, 모델, 수량, 재판매 가능 여부, 비용, 상태 보정계수, 입찰 일정,
최저입찰가가 없으면 HOLD 처리한다. CLI는 기본적으로 CANDIDATE만 출력한다.
비용에는 수리비, 배송 및 수령 비용, 수수료, 세금 등을 포함한다.
공매 조건, 브랜드 진품 여부, 정상 작동 여부, 재판매 제한은 직접 확인한다.

## 다음 작업

1. 실제 인증키로 Onbid API 호출 및 응답 fixture 확보, 상세 필드 매핑 확정.
2. 일괄 혼합 품목 구성품별 평가 및 가격 근거 검토 UI.
3. 허용된 중고시세 데이터 소스 확보, 과거 가격 백테스트.
4. 저장·중복 제거·신규 후보 알림.

## V0.2.1 실제 응답 검증 및 1차 필터

2026-12-19 사용자 Windows 환경에서 인증된 목록 API 조회 성공.
경기도 조회 결과 182건 중 첫 10건을 받은 응답에서 50만원 상한을 요청했음에도
1,280만원 및 129,401,202원 물건과 입찰 마감 물건이 포함되었다.
서버 조건은 참고로만 사용하며, 수집 후 진행 상태/입찰 기간/총액/가격/지역을 로컬에서 재검증한다.
시세조사 이전의 1차 선별이며 이 결과는 적정가 평가나 매입 추천이 아니다.

```powershell
python -m bid_filter collect --region 경기도 --pages 10 --rows 50 --budget 500000 --output lots.json
```

`--output`은 Windows PowerShell의 리디렉션 인코딩과 관계없이 UTF-8 JSON으로 저장하고,
터미널에는 요약만 표시한다. `--agency 경찰` 또는 `--keyword 노트북`은 선택 사항.
`--include-excluded`로 제외된 원본 및 사유를 별도 저장할 수 있다.
`prefilter.reason_counts`는 중복 사유를 포함하므로 합계가 제외 건수보다 클 수 있다.
`truncated=true`이면 전체 조회 결과가 아닌 수집된 범위의 결과만 제공한다.

## V0.3 AI 기반 시세 조사 및 잠정 후보 선별

OpenAI API 키와 웹 검색 지원 모델이 필요하다. 온비드 키와 별개이며,
ChatGPT 구독 자체는 API 크레딧이 아니다. 모델 호출·웹 검색 비용을 제한하기 위해
기본 5개, 실행당 최대 20개 물건만 조회한다.

```powershell
python -m pip install -r requirements-ai.txt
$env:OPENAI_API_KEY = Read-Host "OpenAI API key"
$env:OPENAI_MODEL = Read-Host "Web search supported model ID"
python -m bid_filter research-batch lots.json --limit 5 --output market.json
```

AI 응답은 구조화 JSON으로 수신한다. 출처 URL이 실제 도구 응답의 출처 목록과
일치하는 비교 자료만 사용한다. 동일 모델/구성, 등록일, 가격 유형, 단가,
최소 증거 수를 확인한다. 모델 식별은 온비드 모델 필드 또는 제목에서 정확한 모델
문자열이 확인되어야 하고, 수량은 명확한 개수 원문과 AI 식별값이 일치해야 한다.
AI가 주장한 비교 매물 가격/상태가 출처 본문에 정말 존재하는지까지 자동 검증한 것은 아니다.

V0.3 결과는 `PROVISIONAL`(검토 우선), `HOLD`, `REJECT`이며
`CANDIDATE` 또는 사람 확인 상태로 자동 승격되지 않는다. 실제 매입 전 공고문,
정품·잠금·저당채무·인수조건·운반·수리비 등을 원문과 실물에서 직접 확인한다.
기본 가정은 물건당 비용 30,000원, 재판매 가치 계수 0.70이며
`--cost`, `--factor`, `--budget`으로 조정 가능하다. 경험적·보수적 초기값이며
실측 비용이나 시세로 검증된 숫자는 아니다.

`market.json`에는 원본 AI 조사, 도구에서 제공한 출처 URL, 필터링된 근거,
잠정 가치 및 제외 사유와 오류 유형을 저장한다. 모델/검색 도구 실 호출은
API 자격증명 확보 후 검증해야 한다.
