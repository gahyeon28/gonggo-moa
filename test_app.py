import collector
import db

TODAY = db.today_str()  # 예시 데이터 날짜가 오늘 기준으로 옮겨짐


def make_conn():
    conn = db.connect(":memory:")
    db.upsert_jobs(conn, collector.load_sample())
    return conn


def test_normalize_both_sources():
    rows = {r["id"]: r for r in collector.load_sample()}
    assert len(rows) == 10  # 알리오 5 + 나라일터 5 (합격자 발표 1건 제외)
    assert "G800004" not in rows
    # 나라일터는 type01/type02가 뒤바뀌어 와도 접두어로 구분
    assert rows["G800001"]["source"] == "지방공무원"
    assert rows["G800001"]["recrut_se"] == "경력경쟁채용"
    assert rows["G800002"]["source"] == "국가공무원"
    assert rows["G800002"]["hire_types"] == "계약직"
    # 원문 링크가 없으면 알리오 상세 주소로 대체
    assert rows["A900004"]["url"].endswith("idx=900004")
    bad = collector.from_alio({"recrutPblntSn": 1, "srcUrl": "javascript:alert(1)"})
    assert bad["url"].startswith("https://job.alio.go.kr/")


def test_job_classification():
    assert collector.classify("전산직 채용", "경영.회계.사무") == "경영.회계.사무,정보통신"  # NCS 먼저, 키워드 추가
    assert collector.classify("보건소 간호직 채용") == "보건.의료"
    assert collector.classify("임기제공무원 채용 공고") == "기타"
    jobs = {r["id"]: r["job_fields"] for r in collector.load_sample()}
    assert jobs["A900001"] == "정보통신,경영.회계.사무"
    assert jobs["G800001"] == "정보통신"
    assert jobs["G800002"] == "경영.회계.사무"
    assert jobs["G800003"] == "정보통신"  # '정보화'
    assert jobs["G800006"] == "기타"


def test_upsert_overwrites_same_posting():
    conn = make_conn()
    row = dict(collector.load_sample()[0], title="제목 수정")
    db.upsert_jobs(conn, [row])
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 10
    assert conn.execute("SELECT title FROM jobs WHERE id='A900001'").fetchone()[0] == "제목 수정"


def test_search_filters_and_sorts():
    conn = make_conn()
    ids = lambda **kw: {j["id"] for j in db.search_jobs(conn, today=TODAY, **kw)}
    open_jobs = db.search_jobs(conn, today=TODAY)
    assert len(open_jobs) == 9  # 10/30 마감 1건 제외
    assert [j["end_date"] for j in open_jobs] == sorted(j["end_date"] for j in open_jobs)
    assert len(db.search_jobs(conn, include_closed=True, today=TODAY)) == 10
    assert ids(q="데이터") == {"A900003"}
    assert ids(region="경기") == {"A900002", "A900005"}
    assert ids(hire_type="청년인턴") == {"A900002"}
    assert ids(source="공무원") == {"G800001", "G800002", "G800005", "G800006"}
    assert ids(source="교육청") == {"G800003"}
    assert ids(job="정보통신", source="공무원") == {"G800001"}
    assert ids(job="보건.의료") == {"G800005"}
    assert ids(job="기타") == {"G800006"}


def test_stats():
    s = db.stats(make_conn(), today=TODAY)
    assert s["total"] == 9
    assert s["it"] == 5
    assert s["closing_week"] == 2  # 11/10, 11/12 마감
    assert s["headcount"] == 25 + 40 + 3 + 60
    assert dict(s["by_source"]) == {"공공기관": 4, "지방공무원": 2, "국가공무원": 2, "교육청": 1}
    assert dict(s["by_region"])["경기"] == 2
    assert s["top_insts"][0]["inst_name"] == "예시환경공단"
    assert dict(s["by_field"])["정보통신"] == 5


def test_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.delenv("SERVICE_KEY", raising=False)
    from fastapi.testclient import TestClient
    import app

    with TestClient(app.app) as client:
        res = client.get("/", params={"job": "정보통신", "source": "공무원"})
        assert res.status_code == 200
        assert "전산직 경력경쟁임용시험" in res.text
        assert "공무직 채용" not in res.text
        res = client.get("/stats")
        assert res.status_code == 200
        assert "직무별 공고 수" in res.text


def test_old_schema_is_rebuilt(tmp_path):
    path = str(tmp_path / "old.db")
    import sqlite3
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY, title TEXT)")  # 예전 구조
    old.commit(); old.close()
    conn = db.connect(path)
    assert db.upsert_jobs(conn, collector.load_sample()) == 10


def test_sample_dates_follow_today(monkeypatch):
    from datetime import date
    monkeypatch.setattr(db, "today", lambda: date(2027, 3, 1))
    rows = {r["id"]: r for r in collector.load_sample()}
    assert rows["A900001"]["end_date"] == "20270315"  # 원래 11/20 → 기준일(11/06)에서 14일 뒤
