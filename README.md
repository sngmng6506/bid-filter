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

서울특별시, 인천광역시도 각각 조회 가능. 기본 목록 operation은 이전 문서의
getMvastCltrList와 최신 base URL을 근거로 getMvastCltrList2로 추정한 초기값이다.
정확한 operation은 발급받은 API의 Swagger에서 확인하여 필요하면
`ONBID_LIST_PATH` (base 뒤의 서비스명/operation)로 변경한다.
실제 API 키를 사용한 통합 검증은 아직 수행하지 않았다. 응답 원문을 보존하므로
필드 매핑이 다르면 보완한다. 페이지 제한으로 조회가 잘렸다면 truncated=true.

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

1. 실제 Onbid API 응답 fixture 확보 및 목록/상세 필드 매핑 확정.
2. 일괄 혼합 품목 구성품별 평가 및 가격 근거 검토 UI.
3. 허용된 중고시세 데이터 소스 확보, 과거 가격 백테스트.
4. 저장·중복 제거·신규 후보 알림.
