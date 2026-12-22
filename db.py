"""SQLite 저장소: 테이블 생성, 공고 저장(upsert), 검색."""
import os
import sqlite3
from datetime import date

DB_PATH = os.environ.get("DB_PATH", "jobs.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id          INTEGER PRIMARY KEY,   -- recrutPblntSn (공고 일련번호)
    title       TEXT NOT NULL,         -- recrutPbancTtl
    inst_name   TEXT,                  -- instNm
    hire_types  TEXT,                  -- hireTypeNmLst (예: "정규직,청년인턴")
    regions     TEXT,                  -- workRgnNmLst  (예: "서울,경기")
    ncs_fields  TEXT,                  -- ncsCdNmLst
    recrut_se   TEXT,                  -- recrutSeNm (신입/경력)
    headcount   INTEGER,               -- recrutNope
    start_date  TEXT,                  -- pbancBgngYmd (YYYYMMDD)
    end_date    TEXT,                  -- pbancEndYmd  (YYYYMMDD)
    url         TEXT                   -- srcUrl
);
CREATE INDEX IF NOT EXISTS idx_jobs_end_date ON jobs(end_date);
"""


def connect(path=None):
    conn = sqlite3.connect(path or DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def upsert_jobs(conn, items):
    """API 응답 item(dict) 목록을 저장. 같은 공고는 최신 값으로 덮어씀."""
    rows = [
        (
            it["recrutPblntSn"],
            (it.get("recrutPbancTtl") or "").strip(),
            it.get("instNm"),
            it.get("hireTypeNmLst"),
            it.get("workRgnNmLst"),
            it.get("ncsCdNmLst"),
            it.get("recrutSeNm"),
            it.get("recrutNope"),
            it.get("pbancBgngYmd"),
            it.get("pbancEndYmd"),
            it.get("srcUrl"),
        )
        for it in items
        if it.get("recrutPblntSn") is not None
    ]
    conn.executemany(
        "INSERT OR REPLACE INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows
    )
    conn.commit()
    return len(rows)


def search_jobs(conn, q="", region="", hire_type="", include_closed=False, today=None):
    """키워드/지역/고용형태로 검색. 기본은 마감 안 된 공고만, 마감 임박 순."""
    today = today or date.today().strftime("%Y%m%d")
    sql = "SELECT * FROM jobs WHERE 1=1"
    params = []
    if q:
        sql += " AND (title LIKE ? OR inst_name LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    if region:
        sql += " AND regions LIKE ?"
        params.append(f"%{region}%")
    if hire_type:
        sql += " AND hire_types LIKE ?"
        params.append(f"%{hire_type}%")
    if not include_closed:
        sql += " AND end_date >= ?"
        params.append(today)
    sql += " ORDER BY end_date ASC"
    return conn.execute(sql, params).fetchall()
