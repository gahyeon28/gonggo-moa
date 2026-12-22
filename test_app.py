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


# ---------- 자격 충족도 ----------
import matcher

ME = matcher.clean_profile({"certs": ["정보처리기사", "SQLD"], "toeic": 750, "career": 0})


def sample_match(sn):
    row = next(r for r in collector.load_sample() if r["id"] == f"A{sn}")
    return matcher.match(row["qual_text"], row["pref_text"], ME)


def test_match_ok_with_preference_rate():
    m = sample_match(900001)  # 필수: 정보처리기사 + TOEIC 700 / 우대: 정보보안기사, SQLD
    assert m["status"] == "ok"
    assert m["passed"] == ["정보처리기사", "TOEIC 700점 이상"]
    assert (m["met"], m["total"]) == (1, 2)
    assert m["prefs"] == [(False, "정보보안기사"), (True, "SQLD")]


def test_match_missing_required_wins_over_unsure():
    m = sample_match(900003)  # 경력 3년 필요 + 판단 못 하는 '관련 분야 기사 이상'
    assert m["status"] == "no"
    assert m["missing"] == ["경력 3년 이상"]
    assert m["prefs"][0] == (False, "빅데이터분석기사 / ADsP")  # 한 줄의 자격증은 '그중 하나'로 묶음


def test_match_unsure_and_none():
    m = sample_match(900005)
    assert m["status"] == "check"
    assert m["unsure"] == ["관련 분야 자격증 소지자"]
    assert (m["met"], m["total"]) == (1, 2)  # 정보처리기사 ✓, TOEIC 800 ✕
    assert matcher.match("", "", ME)["status"] == "none"


def test_match_parsing_edge_cases():
    req, pref, unsure = matcher.parse(
        "정보처리기사, 정보보안기사 중 1개 이상 소지자\n토익 스피킹 IM2 이상\n정보처리산업기사 소지자 가점", "")
    assert req == (("cert", ("정보처리기사", "정보보안기사")),)
    assert unsure == ("토익 스피킹 IM2 이상",)  # 토익 '스피킹'은 TOEIC 점수로 보지 않음
    assert pref == (("cert", ("정보처리산업기사",)),)  # '정보처리기사'와 헷갈리지 않음
    assert matcher.parse("SQLP 우대", "")[1] == (("cert", ("SQLP",)),)
    assert matcher.parse("ADsP 소지자", "")[0] == (("cert", ("ADsP",)),)  # ADP와 구분


def test_sort_order():
    ms = [{"status": s, "met": met, "total": 2} for s, met in (("no", 2), ("ok", 0), ("check", 1), ("ok", 2))]
    assert [(m["status"], m["met"]) for m in sorted(ms, key=matcher.sort_key)] == \
        [("ok", 2), ("ok", 0), ("check", 1), ("no", 2)]


def test_clean_profile_rejects_bad_input():
    p = matcher.clean_profile({"certs": ["정보처리기사", "<script>", 3], "toeic": "9999", "career": "abc"})
    assert p == {"certs": ["정보처리기사"], "toeic": 990, "career": 0}
    assert matcher.clean_profile("garbage") == {"certs": [], "toeic": 0, "career": 0}


def test_recollect_keeps_fetched_qualification():
    conn = make_conn()
    db.save_detail(conn, 800001, "", "")  # 나라일터 id라 영향 없음
    row = {r["id"]: r for r in collector.load_sample()}["A900002"]
    db.upsert_jobs(conn, [dict(row, qual_text="", pref_text="", detail_done=0)])  # 목록만 다시 받은 상황
    got = conn.execute("SELECT qual_text, detail_done FROM jobs WHERE id='A900002'").fetchone()
    assert tuple(got) == ("제한 없음", 1)
    conn.execute("UPDATE jobs SET detail_done=0 WHERE id='A900001'")
    assert db.need_detail(conn, 10) == ["900001"]
    db.save_detail(conn, "900001", "새 자격", "새 우대")
    assert db.need_detail(conn, 10) == []


def test_profile_flow(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.delenv("SERVICE_KEY", raising=False)
    from fastapi.testclient import TestClient
    import app

    with TestClient(app.app) as client:
        assert "내 스펙을 등록" in client.get("/").text
        res = client.post("/profile", content="certs=%EC%A0%95%EB%B3%B4%EC%B2%98%EB%A6%AC%EA%B8%B0%EC%82%AC&certs=SQLD&toeic=750&career=0",
                          headers={"content-type": "application/x-www-form-urlencoded"})
        assert res.status_code == 200  # 저장 후 목록으로 이동
        assert "✓ 지원 가능" in res.text and "✕ 지원 불가" in res.text
        assert res.text.index("하반기 신입사원 공개채용") < res.text.index("데이터분석 경력직")  # 가능한 공고가 위로
        fit = client.get("/", params={"fit": "true"}).text
        assert "하반기 신입사원 공개채용" in fit and "데이터분석 경력직" not in fit
        client.cookies.set("profile", "!!broken!!")
        assert client.get("/").status_code == 200  # 깨진 쿠키는 무시
        client.post("/profile", content="reset=1", headers={"content-type": "application/x-www-form-urlencoded"})
        assert "내 스펙을 등록" in client.get("/").text
