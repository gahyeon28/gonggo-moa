"""공공데이터포털 '공공기관 채용정보 조회서비스'에서 진행 중인 공고를 모아 DB에 저장.

실행: SERVICE_KEY=발급받은키 python collector.py
키 없이 실행하면 sample_jobs.json(예시 데이터)을 넣습니다.
"""
import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

import db

API_URL = "https://apis.data.go.kr/1051000/recruitment/list"
PAGE_SIZE = 100  # API 최대값


def fetch_page(service_key, page):
    query = urllib.parse.urlencode({
        "serviceKey": service_key,  # 공공데이터포털의 'Decoding' 키
        "resultType": "json",
        "ongoingYn": "Y",
        "pageNo": page,
        "numOfRows": PAGE_SIZE,
    })
    with urllib.request.urlopen(f"{API_URL}?{query}", timeout=20) as res:
        data = json.loads(res.read().decode("utf-8"))
    if str(data.get("resultCode")) != "200":
        raise RuntimeError(f"API 오류 {data.get('resultCode')}: {data.get('resultMsg')}")
    return data.get("result") or [], int(data.get("totalCount") or 0)


def fetch_all(service_key):
    items, page = [], 1
    while True:
        batch, total = fetch_page(service_key, page)
        items += batch
        if not batch or len(items) >= total:
            return items
        page += 1


def load_sample():
    return json.loads((Path(__file__).parent / "sample_jobs.json").read_text("utf-8"))


def collect():
    key = os.environ.get("SERVICE_KEY")
    items = fetch_all(key) if key else load_sample()
    with db.connect() as conn:
        n = db.upsert_jobs(conn, items)
    print(f"{'API' if key else '샘플'}에서 공고 {n}건 저장")
    return n


if __name__ == "__main__":
    collect()
