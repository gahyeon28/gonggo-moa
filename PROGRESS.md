# PROGRESS

새 세션을 시작할 때 이 파일과 ROADMAP.md를 먼저 읽고 "다음에 할 일"부터 이어갑니다.

## 2026-11-06
- 프로젝트 시작. 주제: 공공기관 채용공고 모아보기
- API 확인: `https://apis.data.go.kr/1051000/recruitment/list` (serviceKey, resultType=json, ongoingYn, pageNo, numOfRows≤100)
  - 응답: `resultCode`, `totalCount`, `result[]` / 주요 필드 recrutPblntSn, recrutPbancTtl, instNm, hireTypeNmLst, workRgnNmLst, ncsCdNmLst, recrutSeNm, recrutNope, pbancBgngYmd, pbancEndYmd, srcUrl
  - 필드명은 공개된 다른 프로젝트 코드로 확인함. 실제 키로는 아직 호출 안 해 봄
- MVP 완성: 수집(collector.py), DB(db.py), 목록 페이지(app.py, templates/index.html), 테스트 3개 통과

## 다음에 할 일
1. 공공데이터포털에서 API 키 발급 → `SERVICE_KEY=... python collector.py`로 실제 수집 확인
2. GitHub 저장소 만들고 올리기
3. ROADMAP 2단계(배포) 시작
