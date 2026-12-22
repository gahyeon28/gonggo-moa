"""SQLite 저장소: 테이블 생성, 공고 저장(upsert), 검색, 통계."""
import os
import sqlite3
from collections import Counter
from datetime import datetime, timedelta, timezone

DB_PATH = os.environ.get("DB_PATH", "gonggo.db")
SCHEMA_VERSION = 3  # jobs 테이블 구조를 바꾸면 1 올리기

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id          TEXT PRIMARY KEY,      -- 'A'+알리오 일련번호 / 'G'+나라일터 일련번호
    source      TEXT NOT NULL,         -- 공공기관 / 국가공무원 / 지방공무원 / 교육청
    title       TEXT NOT NULL,
    inst_name   TEXT,
    hire_types  TEXT,                  -- 예: "정규직,청년인턴"
    regions     TEXT,                  -- 예: "서울,경기" (나라일터는 비어 있음)
    job_fields  TEXT NOT NULL,         -- 직무 (NCS 대분류, 예: "정보통신,경영.회계.사무" / 없으면 "기타")
    recrut_se   TEXT,                  -- 신입/경력, 공개경쟁채용 등
    headcount   INTEGER,               -- 채용 인원 (알리오만)
    start_date  TEXT,                  -- YYYYMMDD
    end_date    TEXT,                  -- YYYYMMDD
    url         TEXT,
    qual_text   TEXT,                  -- 지원자격 원문 (알리오 aplyQlfcCn)
    pref_text   TEXT,                  -- 우대조건·우대사항 원문 (prefCondCn + prefCn)
    detail_done INTEGER NOT NULL DEFAULT 0  -- 지원자격을 받아 왔는지 (알리오 상세 API는 공고당 1번만 부름)
);
CREATE INDEX IF NOT EXISTS idx_jobs_end_date ON jobs(end_date);
"""
COLUMNS = ["id", "source", "title", "inst_name", "hire_types", "regions", "job_fields",
           "recrut_se", "headcount", "start_date", "end_date", "url",
           "qual_text", "pref_text", "detail_done"]
DETAIL_COLUMNS = {"qual_text", "pref_text", "detail_done"}


def connect(path=None):
    conn = sqlite3.connect(path or DB_PATH)
    conn.row_factory = sqlite3.Row
    if conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
        # jobs는 API에서 다시 받으면 되는 캐시라 구조가 바뀌면 지우고 새로 만듦
        conn.executescript(f"DROP TABLE IF EXISTS jobs; PRAGMA user_version = {SCHEMA_VERSION};")
    conn.executescript(SCHEMA)
    return conn


KST = timezone(timedelta(hours=9))  # 배포 서버는 보통 UTC라 한국 날짜로 고정 (한국은 서머타임 없음)


def today():
    return datetime.now(KST).date()


def today_str():
    return today().strftime("%Y%m%d")


def upsert_jobs(conn, rows):
    """collector가 정리한 공고(dict) 목록을 저장. 같은 공고는 최신 값으로 덮어쓰되,
    이미 받아 둔 지원자격은 목록 재수집 때 지워지지 않게 둠."""
    rows = [{c: r.get(c, 0 if c == "detail_done" else None) for c in COLUMNS} for r in rows]
    keep = ", ".join(f"{c}=excluded.{c}" for c in COLUMNS if c not in DETAIL_COLUMNS | {"id"})
    conn.executemany(
        f"INSERT INTO jobs ({','.join(COLUMNS)}) VALUES ({','.join(':' + c for c in COLUMNS)}) "
        f"ON CONFLICT(id) DO UPDATE SET {keep}, "
        "qual_text = COALESCE(NULLIF(excluded.qual_text, ''), jobs.qual_text), "
        "pref_text = COALESCE(NULLIF(excluded.pref_text, ''), jobs.pref_text), "
        "detail_done = MAX(jobs.detail_done, excluded.detail_done)",
        rows,
    )
    conn.commit()
    return len(rows)


def need_detail(conn, limit):
    """지원자격을 아직 못 받은 진행 중 알리오 공고 번호 (마감 임박 순)."""
    rows = conn.execute("SELECT id FROM jobs WHERE id LIKE 'A%' AND detail_done = 0 AND end_date >= ? "
                        "ORDER BY end_date LIMIT ?", (today_str(), limit)).fetchall()
    return [r["id"][1:] for r in rows]


def save_detail(conn, sn, qual_text, pref_text):
    conn.execute("UPDATE jobs SET qual_text=?, pref_text=?, detail_done=1 WHERE id=?",
                 (qual_text, pref_text, f"A{sn}"))
    conn.commit()


def search_jobs(conn, q="", region="", hire_type="", source="", job="",
                include_closed=False, today=None):
    """검색. 기본은 마감 안 된 공고만, 마감 임박 순."""
    sql = "SELECT * FROM jobs WHERE 1=1"
    params = []
    if q:
        sql += " AND (title LIKE ? OR inst_name LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    for col, val in (("regions", region), ("hire_types", hire_type), ("source", source), ("job_fields", job)):
        if val:  # '공무원'은 국가·지방공무원 둘 다 잡힘
            sql += f" AND {col} LIKE ?"
            params.append(f"%{val}%")
    if not include_closed:
        sql += " AND end_date >= ?"
        params.append(today or today_str())
    sql += " ORDER BY end_date ASC"
    return conn.execute(sql, params).fetchall()


def _split_count(values, top=None):
    """'서울,경기' 같은 쉼표 목록을 항목별로 세기."""
    c = Counter(v.strip() for vs in values if vs for v in vs.split(",") if v.strip())
    return c.most_common(top)


def stats(conn, today=None):
    """진행 중 공고 기준 통계."""
    today = today or today_str()
    week_end = (datetime.strptime(today, "%Y%m%d") + timedelta(days=7)).strftime("%Y%m%d")
    open_ = "FROM jobs WHERE end_date >= :today"
    p = {"today": today, "week_end": week_end}
    one = lambda sql: conn.execute(sql, p).fetchone()[0]
    rows = conn.execute(f"SELECT regions, job_fields {open_}", p).fetchall()
    return {
        "total": one(f"SELECT COUNT(*) {open_}"),
        "it": one(f"SELECT COUNT(*) {open_} AND job_fields LIKE '%정보통신%'"),
        "closing_week": one(f"SELECT COUNT(*) {open_} AND end_date <= :week_end"),
        "headcount": one(f"SELECT COALESCE(SUM(headcount), 0) {open_}"),
        "by_source": conn.execute(
            f"SELECT source, COUNT(*) n {open_} GROUP BY source ORDER BY n DESC", p).fetchall(),
        "top_insts": conn.execute(
            f"SELECT inst_name, SUM(headcount) n {open_} AND headcount > 0 "
            "GROUP BY inst_name ORDER BY n DESC LIMIT 10", p).fetchall(),
        "by_region": _split_count(r["regions"] for r in rows),
        "by_field": _split_count(r["job_fields"] for r in rows),
    }
