import collector
import db


def make_conn():
    conn = db.connect(":memory:")
    db.upsert_jobs(conn, collector.load_sample())
    return conn


def test_upsert_overwrites_same_posting():
    conn = make_conn()
    item = dict(collector.load_sample()[0], recrutPbancTtl="제목 수정")
    db.upsert_jobs(conn, [item])
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 5
    assert conn.execute("SELECT title FROM jobs WHERE id=900001").fetchone()[0] == "제목 수정"


def test_search_filters_and_sorts():
    conn = make_conn()
    today = "20261106"
    open_jobs = db.search_jobs(conn, today=today)
    assert len(open_jobs) == 4  # 10/30 마감 1건 제외
    assert [j["end_date"] for j in open_jobs] == sorted(j["end_date"] for j in open_jobs)
    assert len(db.search_jobs(conn, include_closed=True, today=today)) == 5
    assert {j["id"] for j in db.search_jobs(conn, q="데이터", today=today)} == {900003}
    assert {j["id"] for j in db.search_jobs(conn, region="경기", today=today)} == {900002, 900005}
    assert {j["id"] for j in db.search_jobs(conn, hire_type="청년인턴", today=today)} == {900002}


def test_index_page(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.delenv("SERVICE_KEY", raising=False)
    from fastapi.testclient import TestClient
    import app

    with TestClient(app.app) as client:
        res = client.get("/", params={"q": "인턴"})
    assert res.status_code == 200
    assert "체험형 청년인턴" in res.text
    assert "데이터분석" not in res.text
