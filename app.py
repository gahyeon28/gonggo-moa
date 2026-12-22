"""웹 서버: 공고 목록/검색 페이지.

실행: uvicorn app:app --reload
"""
from contextlib import asynccontextmanager
from datetime import date, datetime

from fastapi import FastAPI, Request
from fastapi.templating import Jinja2Templates

import collector
import db

REGIONS = ["서울", "인천", "경기", "강원", "대전", "세종", "충남", "충북", "대구", "경북",
           "부산", "울산", "경남", "광주", "전남", "전북", "제주", "해외"]
HIRE_TYPES = ["정규직", "무기계약직", "계약직", "비정규직", "청년인턴"]


@asynccontextmanager
async def lifespan(app):
    # shortcut: 서버 켤 때 한 번만 수집함. 하루 1회 자동 수집은 ROADMAP 2단계(GitHub Actions/cron).
    collector.collect()
    yield


app = FastAPI(title="공고모아", lifespan=lifespan)
templates = Jinja2Templates(directory="templates")


def d_day(end_date):
    days = (datetime.strptime(end_date, "%Y%m%d").date() - date.today()).days
    return "D-Day" if days == 0 else f"D-{days}" if days > 0 else "마감"


def fmt(ymd):
    return f"{ymd[:4]}.{ymd[4:6]}.{ymd[6:]}" if ymd and len(ymd) == 8 else (ymd or "")


templates.env.filters["d_day"] = d_day
templates.env.filters["fmt"] = fmt


@app.get("/")
def index(request: Request, q: str = "", region: str = "", hire_type: str = "", closed: bool = False):
    with db.connect() as conn:
        jobs = db.search_jobs(conn, q.strip(), region, hire_type, include_closed=closed)
    return templates.TemplateResponse(request, "index.html", {
        "jobs": jobs, "q": q, "region": region, "hire_type": hire_type, "closed": closed,
        "regions": REGIONS, "hire_types": HIRE_TYPES,
    })
