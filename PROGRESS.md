# PROGRESS

새 세션을 시작할 때 이 파일과 ROADMAP.md를 먼저 읽고 "다음에 할 일"부터 이어갑니다.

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
1. 공공데이터포털에서 두 API 활용신청 → `SERVICE_KEY=... python collector.py`로 실제 수집 확인 (아직 실제 키로 호출해 본 적 없음)
2. GitHub 저장소 만들고 올리기
3. ROADMAP 2단계(배포) 시작
