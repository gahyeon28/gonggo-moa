# PROGRESS

새 세션을 시작할 때 이 파일과 ROADMAP.md를 먼저 읽고 "다음에 할 일"부터 이어갑니다.

## 2026-12-23 실제 API 연결
- Render에 SERVICE_KEY 등록 → 실제 수집 성공: 공고 4,574건 저장 (알리오 477 + 나라일터 최근 60일 등록분, 마감 공고 포함)
- 처음 배포 때 나라일터만 "HTTP 에러" → 키 활성화 지연이었음 (브라우저로 소량 호출 시 00 NORMAL SERVICE, 재배포 후 정상)
- 새 키는 '일반 인증키' 하나만 있음 (특수문자 없음, Encoding/Decoding 구분 없이 그대로 사용)
- 로그에서 본 개선점:
  - 수집이 서버 시작 전에 끝나야 해서 시작에 약 1분 걸림 ("No open ports detected" 경고) → 수집을 백그라운드로 돌려 바로 응답하게 하기
  - Render 헬스체크의 `HEAD /`가 405 → HEAD 허용
  - 진행 중 공고가 한 페이지에 전부 나옴 → 페이지 나누기 필요

## 2026-12-22 (3) GitHub 업로드
- 저장소: https://github.com/gahyeon28/gonggo-moa (커밋 6개, 작성자를 gahyeon28로 바꿔서 올림)
- **다음 세션부터는 zip이 아니라 이 저장소를 받아서(clone) 작업하고 push할 것**
- 로컬 작업 폴더는 C:\dev\gonggo-moa (OneDrive 폴더 안에서는 git 작업이 파일 잠금으로 멈춰서 옮김)
- Render 배포 완료: https://gonggo-moa.onrender.com (SERVICE_KEY 없이 예시 데이터로 동작 확인)
  - Vercel은 SQLite를 쓸 수 없어서(읽기 전용 파일 시스템) Render 무료 플랜으로 결정

## 2026-12-22 (2) 실제 공고로 검증
다른 공개 프로젝트가 저장해 둔 실제 알리오 응답(2026-11~12)으로 세 가지를 확인함
- **필드:** 목록 API에 aplyQlfcCn·prefCondCn·prefCn·acbgCondNmLst가 다 들어 있음 (547건 전량을 목록 API로만 수집한 프로젝트 문서로 확인) → 상세 API 호출 코드 삭제
- **실제 문장 (지원자격이 있는 43건):**
  - IT 공고를 포함해 대부분 세부 자격은 첨부파일: "블라인드 채용… 제한없음(단, 지원분야별 조건 상이)", "※ 분야별 응시자격은 첨부된 공고문 참고"
  - prefCn(우대)은 대부분 취업지원대상자·장애인 가점이라 자격증 우대가 거의 없음
  - 43건 중 사전 자격증이 직접 적힌 공고는 1건(대한장애인체육회 전산행정: 정보처리기능사 등)
- **분야별:** 여러 분야 공고는 "[임상교수]", "(전산행정 - 청년인턴)"처럼 분야 제목 아래 자격을 씀 → 분야마다 판단하도록 구현
- 고친 것: 제목 줄(공통·필수·우대·응시자격), 분야 구역, 건너뛸 구역([모집분야/인원] 등), 쉼표로 끝난 줄 잇기, ｏ·ㆍ 글머리표, 결격사유·병역·정년 문구 제외, 다른 어학 시험이 있으면 TOEIC은 '대체 가능', 상위 자격 인정, 학력 코드·경력직 공고 판단
- 결과(43건, 대졸·정보처리기사·SQLD·TOEIC 750·신입 기준): 확인 필요 35 · 불가 4 · 가능 4. 불가 4건은 모두 박사·석사 학력 조건으로 맞게 판단
- DB 구조 버전 4 (edu_cond 추가, detail_done 삭제), 테스트 17개 통과

## 2026-12-22 (1) 자격 충족도 분석
- 아이디어: 공고의 지원자격을 분석해 내 스펙으로 지원 가능한지 보여주기. 잡알리오에는 없는 기능이라 핵심 차별점으로 정함
- 표시 방식: 별점 하나 대신 '지원 가능 여부(가능/불가/확인 필요)' + '우대조건 충족률(N개 중 M개, %)'로 분리
  - 이유: 우대조건을 다 채워도 필수 조건 하나가 없으면 지원 불가라, 점수 하나로 합치면 오해가 생김
- 알리오 상세 API: `https://apis.data.go.kr/1051000/recruitment/detail?sn=...` → aplyQlfcCn(지원자격), prefCondCn·prefCn(우대)
  - → (2)에서 목록 API에 다 들어 있는 것을 확인하고 상세 호출 삭제
- matcher.py: 자격증 사전(CERTS 17개), TOEIC 점수·경력 연수 패턴. 한 줄의 여러 자격증은 '그중 하나'로 봄. 판단 못 하는 문장은 '확인 필요'
- /profile 페이지, 쿠키 저장(서버에 개인정보 저장 안 함), 입력값 검증(clean_profile)
- DB 구조 버전 3 (qual_text, pref_text, detail_done)
- 테스트 16개 통과

## 2026-11-07 점검·수정
- 날짜를 한국 시간(KST) 기준으로 고정 (db.today) — UTC 서버에서 D-day가 하루 어긋나던 문제
- 예시 데이터 날짜를 실행일 기준으로 옮김 — 시간이 지나도 데모·테스트가 깨지지 않음
- 원문 링크는 http(s)만 허용 (외부 데이터의 javascript: 링크 차단)
- 다른 폴더에서 서버를 실행해도 templates를 찾도록 경로 수정
- 테스트 8개 통과

## 2026-11-06 (3) 직무 분류 전체로 확장
- IT 여부(is_it) 대신 직무(job_fields) 컬럼: NCS 대분류 25개 + '기타'
  - 알리오: NCS(ncsCdNmLst) + 제목 키워드 / 나라일터: 제목 키워드만 (collector.JOB_KEYWORDS, classify)
- 목록에 '직무' 필터·배지, 통계에 '직무별 공고 수' (공무원 공고 포함)
- DB에 PRAGMA user_version으로 구조 버전 관리 (바뀌면 jobs 테이블을 지우고 새로 만듦, 캐시라 괜찮음)
- 테스트 7개 통과

## 2026-11-06 (2) 기획 보완
- 차별점 정리: 공공기관 + 공무원 통합 / 전산·IT 직무 특화 / 채용 통계
- 나라일터 API 추가: `https://apis.data.go.kr/1760000/PblJobService/getList` (XML, Begin_de·End_de=yyyy-mm-dd 등록일 기준, numOfRows 큰 값 가능)
  - 응답 필드: idx, title, insttname, regdate, enddate(yyyymmdd), type01, type02, areacode
  - 주의: 실제 응답은 문서와 반대로 type01=공고유형(e..), type02=기관구분(g..). 코드 접두어로 구분하게 처리
  - '합격자' 발표 글은 제외
- DB: id를 'A'/'G' 접두어 문자열로 변경, source·is_it 컬럼 추가, 파일명 gonggo.db로 변경
- IT 분류: NCS '정보통신' 또는 제목 키워드 (collector.IT_KEYWORDS)
- /stats 통계 페이지 추가, 템플릿을 base.html 공통 레이아웃으로 정리
- 테스트 6개 통과

## 2026-11-06 (1) 시작
- 주제: 공공기관 채용공고 모아보기
- 알리오 API: `https://apis.data.go.kr/1051000/recruitment/list` (serviceKey, resultType=json, ongoingYn, pageNo, numOfRows≤100)
  - 주요 필드 recrutPblntSn, recrutPbancTtl, instNm, hireTypeNmLst, workRgnNmLst, ncsCdNmLst, recrutSeNm, recrutNope, pbancBgngYmd, pbancEndYmd, srcUrl
- MVP: 수집, DB, 목록 페이지, 테스트

## 다음에 할 일
1. 페이지 나누기 + 수집을 백그라운드로 (첫 접속 속도) + HEAD 허용 + 화면 아래 데이터 출처 표시
2. 실제 데이터 점검: '확인 필요' 비율 측정, '기타' 직무 제목 보고 JOB_KEYWORDS 보강
3. 자격증 시뮬레이션 기능 (ROADMAP 1.5단계)
