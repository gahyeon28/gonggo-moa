"""공공기관(알리오) + 공무원(나라일터) 채용공고를 모아 DB에 저장.

실행: SERVICE_KEY=발급받은키 python collector.py
키 없이 실행하면 sample_jobs.json(예시 데이터)을 넣습니다.
두 API 모두 공공데이터포털에서 각각 활용신청해야 같은 키로 호출됩니다.
"""
import json
import os
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path

import db

ALIO_URL = "https://apis.data.go.kr/1051000/recruitment/list"   # 재정경제부 공공기관 채용정보
ALIO_DETAIL_URL = "https://apis.data.go.kr/1051000/recruitment/detail"
# shortcut: 개발계정은 하루 1,000회 제한이라 한 번에 상세는 300건까지만. 운영계정 승인 후 늘릴 것
MAX_DETAIL_PER_RUN = 300
NARA_URL = "https://apis.data.go.kr/1760000/PblJobService/getList"  # 인사혁신처 공공취업정보(나라일터)
NARA_DAYS = 60  # 나라일터는 '등록일' 기준 조회라 최근 N일 등록분만 받음

# 나라일터 기관구분(g..)·공고유형(e..) 코드. 실제 응답은 문서와 달리 type01/type02가 뒤바뀌어 와서 접두어로 구분함
NARA_INST = {"g01": "국가공무원", "g02": "지방공무원", "g03": "공공기관", "g04": "교육청"}
NARA_TYPE = {"e01": "공개경쟁채용", "e02": "경력경쟁채용", "e03": "계약직", "e04": "행정지원인력",
             "e06": "공모직위", "e07": "전입공모"}

# 직무 분류 기준: NCS 대분류 (알리오 ncsCdNmLst와 같은 이름). 나라일터는 NCS가 없어 제목 키워드로 분류
# shortcut: 키워드 기반이라 오분류·미분류가 생김. 실제 데이터에서 '기타'로 빠지는 제목을 보고 키워드를 보강할 것
JOB_KEYWORDS = {
    "사업관리": ["사업관리", "프로젝트관리", "PM"],
    "경영.회계.사무": ["행정", "사무", "회계", "경리", "인사", "총무", "기획", "감사", "세무", "관세", "통계"],
    "금융.보험": ["금융", "보험", "투자", "자산운용", "리스크"],
    "교육.자연.사회과학": ["교사", "강사", "교원", "교수", "사서", "학예"],
    "법률.경찰.소방.교도.국방": ["경찰", "소방", "교정", "교도", "군무원", "법무", "법률", "변호사",
                           "보호관찰", "출입국", "경호", "검찰"],
    "보건.의료": ["간호", "보건", "의료", "의사", "약사", "약무", "방사선", "임상", "물리치료", "치위생"],
    "사회복지.종교": ["사회복지", "복지", "상담", "보육", "돌봄", "요양"],
    "문화.예술.디자인.방송": ["디자인", "방송", "예술", "문화", "홍보", "영상", "콘텐츠"],
    "운전.운송": ["운전", "운송", "항해", "선박", "기관사", "철도", "항공", "집배"],
    "영업판매": ["영업", "판매", "마케팅"],
    "경비.청소": ["경비", "청원경찰", "미화", "청소"],
    "이용.숙박.여행.오락.스포츠": ["체육", "스포츠", "관광", "여행", "숙박"],
    "음식서비스": ["조리", "급식", "영양"],
    "건설": ["건축", "토목", "시설", "조경", "도시계획", "지적", "측량", "건설"],
    "기계": ["기계", "정비", "설비"],
    "재료": ["재료", "금속"],
    "화학": ["화공", "화학", "바이오", "생명"],
    "섬유.의복": ["섬유", "의복", "봉제"],
    "전기.전자": ["전기", "전자", "반도체"],
    "정보통신": ["전산", "정보통신", "정보보호", "정보보안", "정보화", "정보기술", "IT", "ICT",
             "데이터", "소프트웨어", "네트워크", "인공지능", "AI", "디지털"],
    "식품가공": ["식품"],
    "인쇄.목재.가구.공예": ["인쇄", "목공", "가구", "공예"],
    "환경.에너지.안전": ["환경", "에너지", "안전", "원자력", "방재"],
    "농림어업": ["농업", "농촌지도", "임업", "산림", "수산", "축산", "수의", "어업", "녹지"],
    "연구": ["연구"],
}
JOB_FIELDS = list(JOB_KEYWORDS) + ["기타"]


def classify(title, ncs_fields=""):
    """NCS 분류(있으면) + 제목 키워드로 직무를 정해 '정보통신,경영.회계.사무' 형태로 반환."""
    fields = [f.strip() for f in (ncs_fields or "").split(",") if f.strip()]
    fields += [f for f, kws in JOB_KEYWORDS.items()
               if f not in fields and any(k in (title or "") for k in kws)]
    return ",".join(fields) or "기타"


def get(url, params):
    with urllib.request.urlopen(f"{url}?{urllib.parse.urlencode(params)}", timeout=30) as res:
        return res.read().decode("utf-8")


# ---------- 알리오 (공공기관) ----------
def fetch_alio(key):
    items, page = [], 1
    while True:
        data = json.loads(get(ALIO_URL, {"serviceKey": key, "resultType": "json", "ongoingYn": "Y",
                                         "pageNo": page, "numOfRows": 100}))
        if str(data.get("resultCode")) != "200":
            raise RuntimeError(f"알리오 API 오류 {data.get('resultCode')}: {data.get('resultMsg')}")
        batch = data.get("result") or []
        items += batch
        if not batch or len(items) >= int(data.get("totalCount") or 0):
            return items
        page += 1


def alio_texts(it):
    """지원자격, 우대(우대조건 + 우대사항) 원문"""
    pref = "\n".join(t for t in (it.get("prefCondCn"), it.get("prefCn")) if t)
    return (it.get("aplyQlfcCn") or "").strip(), pref.strip()


def fetch_alio_detail(key, sn):
    data = json.loads(get(ALIO_DETAIL_URL, {"serviceKey": key, "resultType": "json", "sn": sn}))
    if str(data.get("resultCode")) != "200":
        raise RuntimeError(f"알리오 상세 API 오류 {data.get('resultCode')}: {data.get('resultMsg')}")
    return alio_texts(data.get("result") or {})


def from_alio(it):
    sn, title, ncs = it.get("recrutPblntSn"), (it.get("recrutPbancTtl") or "").strip(), it.get("ncsCdNmLst")
    qual, pref = alio_texts(it)
    return {
        "id": f"A{sn}", "source": "공공기관", "title": title, "inst_name": it.get("instNm"),
        "hire_types": it.get("hireTypeNmLst"), "regions": it.get("workRgnNmLst"),
        "job_fields": classify(title, ncs),
        "recrut_se": it.get("recrutSeNm"), "headcount": it.get("recrutNope"),
        "start_date": it.get("pbancBgngYmd"), "end_date": it.get("pbancEndYmd"),
        # 외부 데이터라 http(s) 링크만 허용 (javascript: 같은 링크 차단)
        "url": src if (src := it.get("srcUrl") or "").startswith(("http://", "https://"))
        else f"https://job.alio.go.kr/recruitview.do?idx={sn}",
        # 목록 응답에 지원자격이 이미 들어 있으면 상세 API를 부르지 않음
        "qual_text": qual, "pref_text": pref, "detail_done": int("aplyQlfcCn" in it),
    }


# ---------- 나라일터 (공무원·교육청) ----------
def fetch_nara(key):
    end = db.today()
    params = {"serviceKey": key, "numOfRows": 1000,
              "Begin_de": (end - timedelta(days=NARA_DAYS)).isoformat(), "End_de": end.isoformat()}
    items, page = [], 1
    while True:
        root = ET.fromstring(get(NARA_URL, {**params, "pageNo": page}))
        if root.findtext(".//resultCode") != "00":
            msg = root.findtext(".//resultMsg") or root.findtext(".//returnAuthMsg") or root.findtext(".//errMsg")
            raise RuntimeError(f"나라일터 API 오류: {msg}")
        batch = [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("item")]
        items += batch
        if not batch or len(items) >= int(root.findtext(".//totalCount") or 0):
            return items
        page += 1


def from_nara(it):
    title = it.get("title", "")
    if "합격자" in title:  # 채용공고가 아니라 결과 발표
        return None
    codes = [it.get("type01", ""), it.get("type02", "")]
    inst = next((NARA_INST[c] for c in codes if c in NARA_INST), "공무원")
    kind = next((NARA_TYPE[c] for c in codes if c in NARA_TYPE), "")
    return {
        "id": f"G{it['idx']}", "source": inst, "title": title, "inst_name": it.get("insttname"),
        "hire_types": "계약직" if kind == "계약직" else "", "regions": "", "job_fields": classify(title),
        "recrut_se": kind, "headcount": None,
        "start_date": it.get("regdate"), "end_date": it.get("enddate"),
        "url": f"https://www.gojobs.go.kr/apmView.do?empmnsn={it['idx']}",
    }


def normalize(alio_items, nara_items):
    rows = [from_alio(it) for it in alio_items if it.get("recrutPblntSn") is not None]
    rows += [r for r in (from_nara(it) for it in nara_items if it.get("idx")) if r]
    return rows


SAMPLE_BASE = date(2026, 11, 6)  # 예시 데이터 날짜를 만든 기준일


def load_sample():
    """예시 데이터. 날짜를 오늘 기준으로 옮겨서 언제 실행해도 '진행 중' 공고가 보이게 함."""
    data = json.loads((Path(__file__).parent / "sample_jobs.json").read_text("utf-8"))
    rows = normalize(data["alio"], data["nara"])
    gap = db.today() - SAMPLE_BASE
    for r in rows:
        for k in ("start_date", "end_date"):
            r[k] = (datetime.strptime(r[k], "%Y%m%d") + gap).strftime("%Y%m%d")
    return rows


def collect():
    key = os.environ.get("SERVICE_KEY")
    if not key:
        rows = load_sample()
    else:
        raw = {}
        for name, fetch in (("알리오", fetch_alio), ("나라일터", fetch_nara)):
            try:
                raw[name] = fetch(key)
            except Exception as e:  # 한쪽 API가 실패해도 다른 쪽은 저장
                print(f"[{name}] 수집 실패: {e}")
                raw[name] = []
        rows = normalize(raw["알리오"], raw["나라일터"])
    with db.connect() as conn:
        n = db.upsert_jobs(conn, rows)
        print(f"{'API' if key else '샘플'}에서 공고 {n}건 저장")
        if key:
            collect_details(conn, key)
    return n


def collect_details(conn, key):
    sns = db.need_detail(conn, MAX_DETAIL_PER_RUN)
    for i, sn in enumerate(sns):
        try:
            db.save_detail(conn, sn, *fetch_alio_detail(key, sn))
        except Exception as e:  # 호출 한도 초과 등: 받은 것까지만 저장하고 다음 수집 때 이어서
            print(f"[알리오 상세] {i}/{len(sns)}건 받고 중단: {e}")
            return
    print(f"[알리오 상세] 지원자격 {len(sns)}건 저장")


if __name__ == "__main__":
    collect()
