# 공고모아

공공기관 채용공고를 한곳에서 검색하고, 마감 임박 순으로 볼 수 있는 웹 서비스입니다.
공공데이터포털의 **재정경제부(구 기획재정부)_공공기관 채용정보 조회서비스** Open API를 사용합니다.

## 주요 기능
- 공공기관 채용공고 자동 수집 → SQLite 저장
- 기관명·공고 제목 검색, 근무지역·고용형태 필터
- 마감일 D-day 표시, 마감 임박(7일 이내) 강조

## 기술 스택
Python · FastAPI · Jinja2 · SQLite · pytest

## 실행 방법
```bash
pip install -r requirements.txt
uvicorn app:app --reload
# → http://localhost:8000
```
API 키 없이 실행하면 `sample_jobs.json`의 **예시 데이터**로 동작합니다.

### 실제 데이터로 실행하기
1. [공공데이터포털](https://www.data.go.kr/data/15125273/openapi.do)에서 회원가입 후 **활용신청** (개발계정은 자동 승인)
2. 마이페이지에서 **일반 인증키(Decoding)** 를 복사
3. 환경변수로 넣고 실행
```bash
# macOS / Linux
SERVICE_KEY=발급받은키 uvicorn app:app --reload
# Windows PowerShell
$env:SERVICE_KEY="발급받은키"; uvicorn app:app --reload
```

## 테스트
```bash
python -m pytest -q
```

## 구조
```
app.py           웹 서버 (목록·검색 페이지)
collector.py     API 수집 → DB 저장
db.py            테이블 정의, 저장, 검색 SQL
templates/       HTML 화면
sample_jobs.json 키 없이 개발할 때 쓰는 예시 데이터
ROADMAP.md       앞으로 만들 기능
PROGRESS.md      작업 기록 (다음에 이어서 할 일)
```

## 데이터 출처
공공데이터포털 「공공기관 채용정보 조회서비스」 (공공기관 경영정보 공개시스템 ALIO 기반)
