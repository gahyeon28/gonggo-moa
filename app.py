"""웹 서버: 공고 목록/검색 페이지, 내 스펙 등록, 통계 페이지.

실행: uvicorn app:app --reload
"""
import base64
import binascii
import json
import threading
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlencode

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import collector
import db
import matcher

PAGE_SIZE = 30
PROFILE_COOKIE = "profile"  # 내 스펙은 서버 DB가 아니라 사용자 브라우저 쿠키에만 저장

REGIONS = ["서울", "인천", "경기", "강원", "대전", "세종", "충남", "충북", "대구", "경북",
           "부산", "울산", "경남", "광주", "전남", "전북", "제주", "해외"]
HIRE_TYPES = ["정규직", "무기계약직", "계약직", "비정규직", "청년인턴"]
SOURCES = ["공공기관", "공무원", "국가공무원", "지방공무원", "교육청"]


COLLECTING = threading.Event()  # 수집 중이면 set → 빈 목록 대신 '불러오는 중' 안내


def collect_in_background():
    COLLECTING.set()
    try:
        collector.collect()
    finally:
        COLLECTING.clear()


@asynccontextmanager
async def lifespan(app):
    # 수집(약 1분)을 기다리지 않고 서버를 바로 열기. 수집은 뒤에서 돌리고 끝나면 목록에 반영됨
    app.state.collector = threading.Thread(target=collect_in_background, daemon=True)
    app.state.collector.start()
    yield


app = FastAPI(title="공고모아", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


def d_day(end_date):
    if not (end_date or "").isdigit() or len(end_date) != 8:
        return "상시"
    days = (datetime.strptime(end_date, "%Y%m%d").date() - db.today()).days
    return "D-Day" if days == 0 else f"D-{days}" if days > 0 else "마감"


def fmt(ymd):
    return f"{ymd[:4]}.{ymd[4:6]}.{ymd[6:]}" if ymd and len(ymd) == 8 else (ymd or "")


templates.env.filters["d_day"] = d_day
templates.env.filters["fmt"] = fmt


def read_profile(request):
    """쿠키의 내 스펙. 없거나 깨졌으면 None."""
    raw = request.cookies.get(PROFILE_COOKIE)
    if not raw:
        return None
    try:
        return matcher.clean_profile(json.loads(base64.urlsafe_b64decode(raw)))
    except (binascii.Error, ValueError):
        return None


@app.api_route("/", methods=["GET", "HEAD"])  # Render 헬스체크가 HEAD로 확인함
def index(request: Request, q: str = "", region: str = "", hire_type: str = "", source: str = "",
          job: str = "", closed: bool = False, fit: bool = False, page: int = 1):
    with db.connect() as conn:
        jobs = db.search_jobs(conn, q.strip(), region, hire_type, source, job, include_closed=closed)
    profile = read_profile(request)
    if profile:
        results = [(j, matcher.match(j["qual_text"], j["pref_text"], profile, j["edu_cond"], j["recrut_se"]))
                   for j in jobs]
        if fit:
            results = [r for r in results if r[1]["status"] == "ok"]
        results.sort(key=lambda r: matcher.sort_key(r[1]))  # 안정 정렬이라 같은 그룹 안에서는 마감 임박 순 유지
    else:
        results = [(j, None) for j in jobs]
    # 정렬을 전체에 먼저 한 뒤 자름 (그래야 1페이지가 '지원 가능'부터 시작)
    total = len(results)
    pages = max(1, -(-total // PAGE_SIZE))
    page = min(max(page, 1), pages)
    results = results[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
    keep = urlencode([(k, v) for k, v in request.query_params.multi_items() if k != "page"])
    return templates.TemplateResponse(request, "index.html", {
        "results": results, "profile": profile, "q": q, "region": region, "hire_type": hire_type,
        "source": source, "job": job, "closed": closed, "fit": fit, "regions": REGIONS,
        "hire_types": HIRE_TYPES, "sources": SOURCES, "job_fields": collector.JOB_FIELDS,
        "collecting": COLLECTING.is_set(), "gm": gm_data(profile),
        "total": total, "page": page, "pages": pages, "page_links": page_links(page, pages), "keep": keep,
    })


def page_links(page, pages):
    """1 … 4 5 [6] 7 8 … 50 처럼 보여줄 페이지 번호 (None = 생략 표시)"""
    shown = sorted({1, pages, *range(max(1, page - 2), min(pages, page + 2) + 1)})
    out = []
    for n in shown:
        if out and n - out[-1] > 1:
            out.append(None)
        out.append(n)
    return out


def gm_data(profile):
    """브라우저의 가산점 계산(static/bonus.js)에 넘길 값: 내 스펙, 자격증 이름, 상위→하위 자격"""
    p = profile or matcher.clean_profile({})
    return {"profile": {"certs": p["certs"], "toeic": p["toeic"]}, "certs": list(matcher.CERTS),
            "implies": {k: sorted(v) for k, v in matcher.IMPLIES.items()}}


@app.get("/jobs/{job_id}")
def job_page(request: Request, job_id: str):
    with db.connect() as conn:
        j = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if not j:
        raise HTTPException(404, "공고를 찾을 수 없어요 (마감 후 정리됐을 수 있어요)")
    profile = read_profile(request)
    m = matcher.match(j["qual_text"], j["pref_text"], profile, j["edu_cond"], j["recrut_se"]) if profile else None
    return templates.TemplateResponse(request, "detail.html", {"j": j, "m": m, "profile": profile,
                                                              "gm": gm_data(profile)})


@app.get("/profile")
def profile_page(request: Request):
    profile = read_profile(request) or matcher.clean_profile({})
    return templates.TemplateResponse(request, "profile.html", {"profile": profile, "certs": matcher.CERTS,
                                                               "edu_levels": matcher.EDU_LEVELS})


@app.post("/profile")
async def save_profile(request: Request):
    form = parse_qs((await request.body()).decode("utf-8"))
    res = RedirectResponse("/", status_code=303)
    if "reset" in form:
        res.delete_cookie(PROFILE_COOKIE)
        return res
    profile = matcher.clean_profile({"certs": form.get("certs", []),
                                     "toeic": (form.get("toeic") or ["0"])[0],
                                     "career": (form.get("career") or ["0"])[0],
                                     "edu": (form.get("edu") or [""])[0]})
    value = base64.urlsafe_b64encode(json.dumps(profile).encode()).decode()
    res.set_cookie(PROFILE_COOKIE, value, max_age=60 * 60 * 24 * 365, httponly=True, samesite="lax")
    return res


@app.get("/stats")
def stats_page(request: Request):
    with db.connect() as conn:
        s = db.stats(conn)
    return templates.TemplateResponse(request, "stats.html", {"s": s})
