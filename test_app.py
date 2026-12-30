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
        app.app.state.collector.join()  # 뒤에서 도는 수집이 끝날 때까지 기다림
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

ME = matcher.clean_profile({"certs": ["정보처리기사", "SQLD"], "toeic": 750, "career": 0, "edu": "대졸(4년)"})


def sample_match(sn):
    r = next(r for r in collector.load_sample() if r["id"] == f"A{sn}")
    return matcher.match(r["qual_text"], r["pref_text"], ME, r["edu_cond"], r["recrut_se"])


def test_match_ok_with_preference_rate():
    m = sample_match(900001)  # 필수: 정보처리기사 + TOEIC 700 / 우대: 정보보안기사, SQLD
    assert m["status"] == "ok"
    assert m["passed"] == ["정보처리기사", "TOEIC 700점 이상"]
    assert (m["met"], m["total"]) == (1, 2)
    assert m["prefs"] == [(False, "정보보안기사"), (True, "SQLD")]


def test_match_by_field():
    m = sample_match(900002)  # 공통 + (사무행정)(전산행정)(국제교류)
    assert {f["name"]: f["status"] for f in m["fields"]} == {"사무행정": "no", "전산행정": "ok", "국제교류": "check"}
    assert m["status"] == "ok"  # 가장 좋은 분야(전산행정) 기준
    by = {f["name"]: f for f in m["fields"]}
    assert by["사무행정"]["missing"] == ["컴퓨터활용능력 2급"]
    assert by["전산행정"]["passed"] == ["정보처리기능사 / 전자계산기기능사"]  # 정보처리기사 → 기능사 이상 충족, 줄바꿈된 목록도 이어 읽음
    assert by["국제교류"]["unsure"] == ["TOEIC 800점 이상 (다른 어학 시험으로 대체 가능)"]


def test_match_structured_fields():
    m = sample_match(900003)  # 경력직 공고 + 경력 3년 + 학력 대졸(4년) 이상
    assert m["status"] == "no"
    assert m["passed"] == ["학력 대졸(4년) 이상"]
    assert m["missing"] == ["경력직 공고 (신입 불가)", "경력 3년 이상"]
    high_school = dict(ME, edu="고졸")
    assert matcher.match("", "", high_school, "대졸(4년),석사")["missing"] == ["학력 대졸(4년) 이상"]
    assert matcher.match("", "", high_school, "학력무관")["status"] == "none"
    assert matcher.match("", "", dict(ME, edu=""), "석사")["status"] == "none"  # 학력 안 고르면 판단 안 함


def test_match_attachment_pointer_is_unsure():
    m = sample_match(900005)
    assert m["status"] == "check"
    assert "※ 분야별 응시자격은 첨부된 공고문 참고" in m["unsure"]


# 실제 알리오 공고(2026-11~12) 지원자격 글에서 가져온 문장들
def test_real_postings():
    nia = ("- 블라인드 채용에 따른 학력, 전공, 성별, 어학성적 등 제한없음(단, 지원분야별 조건 상이)\n"
           "[NIA의 일반직 정년(만 60세)을 초과한 자는 지원 불가]\n- 해외여행에 결격사유가 없는 자")
    assert matcher.match(nia, "", ME)["status"] == "check"
    doctors = ("[공통]\nㅇ 성별·연령·학력 제한 없음\nㅇ 의사 면허 보유자\n\n[임상교수]\nㅇ 전문의 자격증 보유자\n"
               "ㅇ 임용예정일 기준 전임의 2년 이상 수료자 또는 이에 준하는 근무경력 2년 이상인 자(단, 군복무 경력자는 1년 10개월 이상)\n\n"
               "[촉탁전문의]\nㅇ 전문의 자격증 보유자")
    m = matcher.match(doctors, "", ME)
    assert [f["name"] for f in m["fields"]] == ["임상교수", "촉탁전문의"]  # '(단, 군복무…)' 괄호 설명은 분야 아님
    assert m["fields"][0]["missing"] == ["경력 2년 이상"] and m["status"] == "check"
    boiler = "- 강원랜드 인사규정 상 채용 결격사유에 해당되지 않는 자(채용 결격사유 참조)\n- 병역필 또는 면제자"
    assert matcher.match(boiler, "", ME)["status"] == "ok"  # 결격사유·병역 문구는 역량 조건이 아님
    sections = "[모집분야/인원]\n응급의학과_응급전담전문의 3명\n\n[자격요건]\n[필수] 의사면허 및 모집분야 전문의 자격 소지자"
    assert matcher.match(sections, "", ME)["unsure"] == ["[필수] 의사면허 및 모집분야 전문의 자격 소지자"]
    assert matcher._header("[촉탁전문의]") == ("field", "촉탁전문의")  # '전문의' 안의 '문의'를 문의처로 착각하지 않음
    assert matcher._header("공통자격") == ("req", None) and matcher._header("□ 응시자격") == ("req", None)


def test_match_parsing_edge_cases():
    common, fields, pref = matcher.parse(
        "정보처리기사, 정보보안기사 중 1개 이상 소지자\n토익 스피킹 IM2 이상\n정보처리산업기사 소지자 가점", "")
    assert common["req"] == [("cert", ("정보처리기사", "정보보안기사"))]
    assert common["other_lang"] and fields == []  # 토익 '스피킹'은 TOEIC 점수로 보지 않음
    assert pref == (("cert", ("정보처리산업기사",)),)  # '정보처리기사'와 헷갈리지 않음
    assert matcher.parse("SQLP 우대", "")[2] == (("cert", ("SQLP",)),)
    assert matcher.parse("ADsP 소지자", "")[0]["req"] == [("cert", ("ADsP",))]  # ADP와 구분
    assert matcher.parse("[우대]\n① SQLD 소지자", "")[2] == (("cert", ("SQLD",)),)  # [우대] 제목 아래 항목


def test_sort_order():
    ms = [{"status": s, "met": met, "total": 2} for s, met in (("no", 2), ("ok", 0), ("check", 1), ("ok", 2))]
    assert [(m["status"], m["met"]) for m in sorted(ms, key=matcher.sort_key)] == \
        [("ok", 2), ("ok", 0), ("check", 1), ("no", 2)]


def test_clean_profile_rejects_bad_input():
    p = matcher.clean_profile({"certs": ["정보처리기사", "<script>", 3], "toeic": "9999", "career": "abc", "edu": "대학원"})
    assert p == {"certs": ["정보처리기사"], "toeic": 990, "career": 0, "edu": ""}
    assert matcher.clean_profile("garbage") == {"certs": [], "toeic": 0, "career": 0, "edu": ""}


def test_profile_flow(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.delenv("SERVICE_KEY", raising=False)
    from fastapi.testclient import TestClient
    import app

    with TestClient(app.app) as client:
        app.app.state.collector.join()  # 뒤에서 도는 수집이 끝날 때까지 기다림
        assert "내 스펙을 등록" in client.get("/").text
        res = client.post("/profile", content="certs=%EC%A0%95%EB%B3%B4%EC%B2%98%EB%A6%AC%EA%B8%B0%EC%82%AC&certs=SQLD&toeic=750&career=0"
                          "&edu=%EB%8C%80%EC%A1%B8%284%EB%85%84%29",
                          headers={"content-type": "application/x-www-form-urlencoded"})
        assert res.status_code == 200  # 저장 후 목록으로 이동
        assert "✓ 지원 가능" in res.text and "✕ 지원 불가" in res.text
        assert "전산행정" in res.text and "대졸(4년)" in res.text  # 분야별 결과, 내 스펙 요약
        assert res.text.index("하반기 신입사원 공개채용") < res.text.index("데이터분석 경력직")  # 가능한 공고가 위로
        fit = client.get("/", params={"fit": "true"}).text
        assert "하반기 신입사원 공개채용" in fit and "데이터분석 경력직" not in fit
        client.cookies.set("profile", "!!broken!!")
        assert client.get("/").status_code == 200  # 깨진 쿠키는 무시
        client.post("/profile", content="reset=1", headers={"content-type": "application/x-www-form-urlencoded"})
        assert "내 스펙을 등록" in client.get("/").text


def test_background_collect_and_head(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))
    import threading
    from fastapi.testclient import TestClient
    import app

    release = threading.Event()
    monkeypatch.setattr(app.collector, "collect", lambda: release.wait(5))  # 오래 걸리는 수집 흉내
    with TestClient(app.app) as client:
        assert client.head("/").status_code == 200  # 수집이 안 끝나도 서버는 바로 응답
        assert "공고를 불러오는 중" in client.get("/").text
        release.set()
        app.app.state.collector.join()
        assert "조건에 맞는 공고가 없어요" in client.get("/").text


def test_job_page_and_bonus_js(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.delenv("SERVICE_KEY", raising=False)
    from fastapi.testclient import TestClient
    import app

    with TestClient(app.app) as client:
        app.app.state.collector.join()
        assert 'href="/jobs/A900001"' in client.get("/").text  # 목록 제목 → 상세 화면
        page = client.get("/jobs/A900001").text
        assert "공고 원문 보기" in page and "가산점 계산" in page and "한국사 1급" in page
        assert client.get("/jobs/없는공고").status_code == 404
        assert client.get("/static/bonus.js").status_code == 200

    import shutil, subprocess, pathlib, pytest
    if not shutil.which("node"):
        pytest.skip("node 없음: 가산점 계산(JS) 테스트 건너뜀")
    test_js = pathlib.Path(__file__).parent / "static" / "bonus.test.js"
    assert subprocess.run(["node", str(test_js)], capture_output=True).returncode == 0


def test_pagination(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.delenv("SERVICE_KEY", raising=False)
    from fastapi.testclient import TestClient
    import app

    monkeypatch.setattr(app, "PAGE_SIZE", 4)  # 진행 중 예시 공고 9건 → 3쪽
    with TestClient(app.app) as client:
        app.app.state.collector.join()
        first = client.get("/").text
        assert "공고 9건 · 1/3쪽" in first and first.count('data-job="') == 4
        last = client.get("/", params={"page": 3}).text
        assert last.count('data-job="') == 1 and "다음 ›" not in last
        assert "3/3쪽" in client.get("/", params={"page": 99}).text  # 범위 밖은 마지막 쪽으로
        kept = client.get("/", params={"source": "공공기관", "page": 1}).text
        assert "1/" not in kept  # 공공기관 4건 → 한 쪽, 페이지 표시 없음
        it = client.get("/", params={"job": "정보통신"}).text  # 정보통신 5건 → 2쪽
        assert 'href="/?job=%EC%A0%95%EB%B3%B4%ED%86%B5%EC%8B%A0&amp;page=2"' in it  # 다음 쪽에도 필터 유지
    assert app.page_links(6, 50) == [1, None, 4, 5, 6, 7, 8, None, 50]
    assert app.page_links(1, 3) == [1, 2, 3]
