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
from datetime import date, timedelta
from pathlib import Path

import db

ALIO_URL = "https://apis.data.go.kr/1051000/recruitment/list"   # 재정경제부 공공기관 채용정보
NARA_URL = "https://apis.data.go.kr/1760000/PblJobService/getList"  # 인사혁신처 공공취업정보(나라일터)
NARA_DAYS = 60  # 나라일터는 '등록일' 기준 조회라 최근 N일 등록분만 받음

# 나라일터 기관구분(g..)·공고유형(e..) 코드. 실제 응답은 문서와 달리 type01/type02가 뒤바뀌어 와서 접두어로 구분함
NARA_INST = {"g01": "국가공무원", "g02": "지방공무원", "g03": "공공기관", "g04": "교육청"}
NARA_TYPE = {"e01": "공개경쟁채용", "e02": "경력경쟁채용", "e03": "계약직", "e04": "행정지원인력",
             "e06": "공모직위", "e07": "전입공모"}

# shortcut: 제목 키워드로 IT 직무를 분류함. 오분류가 보이면 키워드를 조정하거나 상세 내용 기반 분류로 바꿀 것
IT_KEYWORDS = ["전산", "정보통신", "정보보호", "정보보안", "정보화", "정보기술", "IT", "ICT",
               "데이터", "소프트웨어", "네트워크", "빅데이터", "인공지능", "AI", "디지털"]


def is_it(title, ncs_fields=""):
    return int("정보통신" in (ncs_fields or "") or any(k in (title or "") for k in IT_KEYWORDS))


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


def from_alio(it):
    sn, title, ncs = it.get("recrutPblntSn"), (it.get("recrutPbancTtl") or "").strip(), it.get("ncsCdNmLst")
    return {
        "id": f"A{sn}", "source": "공공기관", "title": title, "inst_name": it.get("instNm"),
        "hire_types": it.get("hireTypeNmLst"), "regions": it.get("workRgnNmLst"), "ncs_fields": ncs,
        "recrut_se": it.get("recrutSeNm"), "headcount": it.get("recrutNope"),
        "start_date": it.get("pbancBgngYmd"), "end_date": it.get("pbancEndYmd"),
        "url": it.get("srcUrl") or f"https://job.alio.go.kr/recruitview.do?idx={sn}",
        "is_it": is_it(title, ncs),
    }


# ---------- 나라일터 (공무원·교육청) ----------
def fetch_nara(key):
    end = date.today()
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
        "hire_types": "계약직" if kind == "계약직" else "", "regions": "", "ncs_fields": "",
        "recrut_se": kind, "headcount": None,
        "start_date": it.get("regdate"), "end_date": it.get("enddate"),
        "url": f"https://www.gojobs.go.kr/apmView.do?empmnsn={it['idx']}",
        "is_it": is_it(title),
    }


def normalize(alio_items, nara_items):
    rows = [from_alio(it) for it in alio_items if it.get("recrutPblntSn") is not None]
    rows += [r for r in (from_nara(it) for it in nara_items if it.get("idx")) if r]
    return rows


def load_sample():
    data = json.loads((Path(__file__).parent / "sample_jobs.json").read_text("utf-8"))
    return normalize(data["alio"], data["nara"])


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
    return n


if __name__ == "__main__":
    collect()
