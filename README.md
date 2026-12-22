# 공고모아

공공기관과 공무원 채용공고를 한곳에서 보고, **전산·IT 직무만 골라 보는** 공공 채용 통합 검색 서비스입니다.

## 왜 만들었나
공공 부문 채용공고는 공공기관은 알리오(잡알리오), 공무원·교육청은 나라일터에 따로 올라옵니다.
전산직을 준비하는 사람은 두 사이트를 오가며 제목을 하나하나 읽어 IT 직무를 찾아야 합니다.
공고모아는 두 출처를 합쳐 한 번에 검색하고, IT 직무를 자동으로 분류하고, 채용 동향을 통계로 보여줍니다.

## 주요 기능
- **공공기관 + 공무원 공고 통합**: 재정경제부 공공기관 채용정보 API와 인사혁신처 공공취업정보(나라일터) API를 함께 수집
- **전산·IT 직무 필터**: NCS 직무분야(정보통신)와 제목 키워드(전산, 정보보호, 데이터 등)로 자동 분류
- **검색·필터**: 기관명/제목, 구분(공공기관·국가공무원·지방공무원·교육청), 근무지역, 고용형태
- **마감 관리**: 마감 임박 순 정렬, D-day 표시, 7일 이내 마감 강조
- **채용 통계** (`/stats`): 진행 중 공고 수, IT 공고 수, 구분별·지역별·직무분야별 공고 수, 채용 인원 많은 기관 TOP 10

## 기술 스택
Python · FastAPI · Jinja2 · SQLite · pytest

## 실행 방법
```bash
pip install -r requirements.txt
uvicorn app:app --reload
# → http://localhost:8000 (공고 찾기), http://localhost:8000/stats (채용 통계)
```
API 키 없이 실행하면 `sample_jobs.json`의 **예시 데이터**로 동작합니다.

### 실제 데이터로 실행하기
1. [공공데이터포털](https://www.data.go.kr) 회원가입 후 아래 두 API에 각각 **활용신청** (개발계정은 자동 승인)
   - [재정경제부_공공기관 채용정보 조회서비스](https://www.data.go.kr/data/15125273/openapi.do)
   - [인사혁신처_공공취업정보 조회 서비스](https://www.data.go.kr/data/15156780/openapi.do)
2. 마이페이지에서 **일반 인증키(Decoding)** 복사 (두 API에 같은 키를 씀)
3. 환경변수로 넣고 실행
```bash
# macOS / Linux
SERVICE_KEY=발급받은키 uvicorn app:app --reload
# Windows PowerShell
$env:SERVICE_KEY="발급받은키"; uvicorn app:app --reload
```
한쪽 API만 신청했어도 다른 쪽은 정상 수집됩니다.

## 테스트
```bash
python -m pytest -q
```

## 구조
```
app.py            웹 서버 (공고 찾기, 채용 통계)
collector.py      두 API 수집 → 같은 형식으로 정리 → IT 직무 분류
db.py             테이블 정의, 저장, 검색·통계 SQL
templates/        HTML 화면 (base, index, stats)
sample_jobs.json  키 없이 개발할 때 쓰는 예시 데이터
ROADMAP.md        앞으로 만들 기능
PROGRESS.md       작업 기록 (다음에 이어서 할 일)
```

## 알려진 한계
- 나라일터 공고에는 지역·채용 인원 정보가 없어 지역 필터와 일부 통계는 공공기관 공고 기준입니다.
- IT 직무 분류는 키워드 기반이라 일부 오분류가 있을 수 있습니다.
- 공공기관 공고가 알리오와 나라일터 양쪽에 올라온 경우 중복으로 보일 수 있습니다.

## 데이터 출처
공공데이터포털 「재정경제부_공공기관 채용정보 조회서비스」, 「인사혁신처_공공취업정보 조회 서비스」
