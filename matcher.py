"""공고의 지원 조건을 내 스펙과 비교해 지원 가능 여부와 우대조건 충족률을 계산.

실제 알리오 공고(2026-11~12)를 보고 정한 규칙:
- 확실하게 판단할 수 있는 건 코드로 오는 칸: 학력(acbgCondNmLst), 채용 구분(recrutSeNm: 신입/경력)
- 지원자격 글(aplyQlfcCn)은 대부분 "블라인드 채용, 제한 없음 (단, 분야별 조건 상이)",
  "분야별 응시자격은 첨부된 공고문 참고"처럼 세부 자격을 첨부파일로 넘김 → '확인 필요'
- 글에 자격증·TOEIC·경력 연수가 직접 적혀 있으면 그건 읽어서 판단
- "[필수]", "[우대]", "2. 필수" 같은 제목 줄 아래 항목은 그 제목을 따름
- 여러 분야를 뽑는 공고는 "[임상교수]", "(전산행정 - 청년인턴)"처럼 분야 제목 아래에 분야별 자격을 씀
  → 공통 조건 + 분야별 조건으로 분야마다 따로 판단하고, 가장 좋은 분야 결과를 공고 결과로 씀
- 한 줄에 자격증이 여러 개면 '그중 하나만 있으면 됨'(예: "A, B 중 1개 이상")
"""
import re
from functools import lru_cache

# 정식 이름 → 공고 문장에서 찾을 패턴
CERTS = {
    "정보처리기사": r"정보처리\s*기사",
    "정보처리산업기사": r"정보처리\s*산업\s*기사",
    "정보처리기능사": r"정보처리\s*기능사",
    "정보보안기사": r"정보보안\s*기사",
    "정보보안산업기사": r"정보보안\s*산업\s*기사",
    "정보통신기사": r"정보통신\s*기사",
    "빅데이터분석기사": r"빅데이터\s*분석\s*기사",
    "전자계산기조직응용기사": r"전자계산기\s*조직\s*응용\s*기사",
    "전자계산기기능사": r"전자계산기\s*기능사",
    "네트워크관리사": r"네트워크\s*관리사",
    "리눅스마스터": r"리눅스\s*마스터",
    "SQLD": r"(?<![A-Za-z])SQLD(?![A-Za-z])|SQL\s*개발자",
    "SQLP": r"(?<![A-Za-z])SQLP(?![A-Za-z])|SQL\s*전문가",
    "ADsP": r"(?<![A-Za-z])ADsP(?![A-Za-z])|데이터\s*분석\s*준전문가",
    "ADP": r"(?<![A-Za-z])ADP(?![A-Za-z])|데이터\s*분석\s*전문가",
    "컴퓨터활용능력 1급": r"컴(퓨터)?\s*활(용\s*능력)?\s*1\s*급",
    "컴퓨터활용능력 2급": r"컴(퓨터)?\s*활(용\s*능력)?\s*2\s*급",
    "사무자동화산업기사": r"사무\s*자동화\s*산업\s*기사",
    "한국사 1급": r"한국사(?:능력검정)?(?:시험)?\s*(?:심화\s*)?1\s*급",
    "한국사 2급": r"한국사(?:능력검정)?(?:시험)?\s*(?:심화\s*)?2\s*급",
    "한국사 3급": r"한국사(?:능력검정)?(?:시험)?\s*(?:심화\s*)?3\s*급",
    "전기기사": r"전기\s*기사",
    "전자기사": r"전자\s*기사",
}
_CERT_RE = {name: re.compile(p, re.I) for name, p in CERTS.items()}
# 같은 분야의 상위 자격이 있으면 하위 자격 요건도 충족 ("정보처리기능사 이상" → 정보처리기사도 됨)
# shortcut: 공고가 '이상'을 안 써도 상위 자격을 인정함. 상위 자격 불인정 공고가 보이면 '이상' 여부로 나눌 것
IMPLIES = {
    "정보처리기사": {"정보처리산업기사", "정보처리기능사"},
    "정보처리산업기사": {"정보처리기능사"},
    "정보보안기사": {"정보보안산업기사"},
    "전자계산기조직응용기사": {"전자계산기기능사"},
    "컴퓨터활용능력 1급": {"컴퓨터활용능력 2급"},
    "한국사 1급": {"한국사 2급", "한국사 3급"},
    "한국사 2급": {"한국사 3급"},
}

# 알리오 학력 코드 이름 (낮은 순). 대학 졸업예정자는 보통 '대졸(4년)'로 지원 가능
EDU_LEVELS = ["고졸", "대졸(2~3년)", "대졸(4년)", "석사", "박사"]

PREF_WORDS = re.compile(r"우대|가점|가산")
NO_LIMIT = re.compile(r"제한\s*없|무관")
TOEIC = re.compile(r"(?:TOEIC|토익)(?!\s*(?:스피킹|speaking))\D{0,10}?(\d{3})\s*점", re.I)
CAREER = re.compile(r"경력\s*(\d+)\s*년\s*이상")
# 세부 자격이 글 밖(첨부파일)에 있거나 분야마다 다르다는 표시
ELSEWHERE = re.compile(r"첨부|별첨|공고문|참고|참조|(분야|부문|직종|직무|직급)\s*별")
# 사전으로 판단할 수 없는 조건 (학위·전공·면허 등). 자격증 줄에 섞여 있으면 'A 또는 B' 같은 선택 조건일 수 있어 통째로 확인 필요
CANT_JUDGE = re.compile(r"학위|전공|면허|전문의")
# shortcut: 아래 표현이 있는데 판단 가능한 조건이 없으면 '확인 필요'. 실제 공고를 더 보며 처리 가능한 표현을 늘릴 것
MAYBE_COND = re.compile(r"자격|기사|기능사|어학|외국어|토익\s*스피킹|TOEIC\s*Speaking|OPIc|오픽|TEPS|텝스|TOEFL|토플", re.I)
# TOEIC 말고 다른 어학 시험. 같은 분야에 같이 있으면 TOEIC 기준은 '여러 시험 중 하나'로 봄
OTHER_LANG = re.compile(r"토익\s*스피킹|TOEIC\s*Speaking|OPIc|오픽|TEPS|텝스|TOEFL|토플|JPT|HSK", re.I)
# 역량과 상관없는 공통 문구 (결격사유, 병역, 정년, 근무 가능 등)는 판단에서 뺌
IGNORE = re.compile(r"결격|병역|정년|근무\s*가\s*가능|근무\s*가능|즉시|증빙|허위|해외\s*여행|블라인드\s*채용\s*가이드")
LEAD = re.compile(r"^[□■◆◇▶▷●◎※\s]*(?:\d+\s*[.)]|[가-하]\s*[.)]|[①-⑩])?\s*")
REQ_HEAD = re.compile(r"(공통|필수|자격\s*요건|응시\s*자격|지원\s*자격)\s*(자격|사항|요건)?")
PREF_HEAD = re.compile(r"우대\s*(사항|조건|요건)?")
SKIP_HEAD = re.compile(r"모집|인원|근무|보훈|전형|일정|접수|제출|업무|참고|절차|심사|기준|방법|안내|기타|^문의|문의처|서류|급여|보수|기간|계약")
# 한 분야의 자격 안에 있는 소제목 ("(경력)", "(연구실적물)") — 새 분야가 아님
SUB_HEAD = re.compile(r"(경력|학력|자격증?|어학|외국어|연구\s*실적물?|전공|면허)\s*(요건|기준|사항)?")


def _header(line):
    """제목 줄이면 ('req'|'pref'|'skip'|'field', 분야명), 아니면 None.
    예: "[공통]"·"2. 필수"·"□ 응시자격"→req, "[우대]"→pref, "[모집분야/인원]"→skip, "(전산행정 - 청년인턴)"→field"""
    s = LEAD.sub("", line).strip()
    bracketed = s[:1] in "[(【<" and s[-1:] in "])】>"
    inner = s.strip("[]()【】<> :")
    if not inner or len(inner) > 30:
        return None
    if REQ_HEAD.fullmatch(inner):
        return ("req", None)
    if PREF_HEAD.fullmatch(inner):
        return ("pref", None)
    if SUB_HEAD.fullmatch(inner):
        return ("sub", None)
    if not bracketed or re.search(r"[,，]|^단|이상|이하|경우|\d", inner):  # "(단, 군복무 경력자는 …)" 같은 괄호 설명은 제목 아님
        return None
    return ("skip", None) if SKIP_HEAD.search(inner) else ("field", inner)


BULLETS = " -·•*ㅇ○ｏㆍ\t"


def _lines(text):
    """줄 단위로 나누고 글머리표를 뗌. 쉼표로 끝난 줄은 다음 줄과 이어 붙임 (자격증 목록이 줄바꿈된 경우)"""
    out = []
    for raw in (text or "").splitlines():
        ln = raw.strip(BULLETS)
        if not ln:
            continue
        if out and out[-1].endswith((",", "，", "·")):
            out[-1] += " " + ln
        else:
            out.append(ln)
    return out


def _conditions(line):
    """한 줄에서 판단 가능한 조건들: ('cert', (이름들)), ('toeic', 점수), ('career', 연수)"""
    conds = []
    certs = tuple(n for n, r in _CERT_RE.items() if r.search(line))
    if certs:
        conds.append(("cert", certs))
    if m := TOEIC.search(line):
        conds.append(("toeic", int(m.group(1))))
    if m := CAREER.search(line):
        conds.append(("career", int(m.group(1))))
    return conds


def _short(line, n=70):
    return line if len(line) <= n else line[:n] + "…"


@lru_cache(maxsize=4096)
def parse(qual_text, pref_text):
    """공고 글 → (공통 구역, [(분야명, 구역)], 우대 조건 튜플)
    구역 = (필수 조건 목록, 판단 못 한 문장 목록, 다른 어학 시험이 적혀 있는지). 같은 공고는 캐시."""
    def section():
        return {"req": [], "unsure": [], "other_lang": False}

    common, fields, preferred = section(), [], []
    cur, mode = common, "req"
    for ln in _lines(qual_text):
        if h := _header(ln):
            mode = h[0]
            if mode == "field":
                fields.append((h[1], section()))
                cur, mode = fields[-1][1], "req"
            elif mode == "req" and not fields:
                cur = common
            elif mode == "sub":
                mode = "req"  # 같은 구역 계속
            continue
        if mode == "skip" or IGNORE.search(ln):
            continue
        conds = _conditions(ln)
        if mode == "pref" or PREF_WORDS.search(ln):
            preferred += conds
            continue
        if OTHER_LANG.search(ln):
            cur["other_lang"] = True
            if not conds:
                continue  # 다른 어학 시험 줄은 TOEIC 기준과 함께 판단 (_evaluate)
        if ELSEWHERE.search(ln) or (conds and CANT_JUDGE.search(ln)):
            cur["unsure"].append(_short(ln))
        elif conds:
            cur["req"] += conds
        elif not NO_LIMIT.search(ln) and (CANT_JUDGE.search(ln) or MAYBE_COND.search(ln)):
            cur["unsure"].append(_short(ln))
    for ln in _lines(pref_text):
        preferred += _conditions(ln)
    return common, fields, tuple(preferred)


def _has(profile, cert_names):
    owned = set(profile["certs"])
    owned |= {low for c in profile["certs"] for low in IMPLIES.get(c, ())}
    return bool(owned & set(cert_names))


def _check(cond, profile):
    """(충족 여부, 화면에 보일 이름)"""
    kind, val = cond
    if kind == "cert":
        return _has(profile, val), " / ".join(val)
    if kind == "toeic":
        return profile["toeic"] >= val, f"TOEIC {val}점 이상"
    return profile["career"] >= val, f"경력 {val}년 이상"


def _structured(edu_cond, recrut_se, profile):
    """코드로 오는 칸(학력, 신입/경력)으로 판단한 결과 목록 [(충족 여부, 이름)]"""
    out = []
    levels = [v.strip() for v in (edu_cond or "").split(",") if v.strip()]
    known = [v for v in levels if v in EDU_LEVELS]
    if profile["edu"] and known and "학력무관" not in levels:
        need = min(known, key=EDU_LEVELS.index)  # 분야마다 다르면 가장 낮은 학력 기준 (하나라도 지원 가능하면 가능)
        out.append((EDU_LEVELS.index(profile["edu"]) >= EDU_LEVELS.index(need), f"학력 {need} 이상"))
    if (recrut_se or "").strip() == "경력":
        out.append((profile["career"] > 0, "경력직 공고 (신입 불가)"))
    return out


def _evaluate(sections, base, profile):
    """구역들(공통 + 분야)을 합쳐 판단 → (status, passed, missing, unsure)"""
    passed = [label for ok, label in base if ok]
    missing = [label for ok, label in base if not ok]
    unsure = [u for s in sections for u in s["unsure"]]
    other_lang = any(s["other_lang"] for s in sections)
    for s in sections:
        for cond in s["req"]:
            ok, label = _check(cond, profile)
            if ok:
                passed.append(label)
            elif cond[0] == "toeic" and other_lang:
                unsure.append(f"{label} (다른 어학 시험으로 대체 가능)")
            else:
                missing.append(label)
    if other_lang and not any(c[0] == "toeic" for s in sections for c in s["req"]):
        unsure.append("어학 성적 기준 (TOEIC 외 시험)")
    status = "no" if missing else "check" if unsure else "ok"
    return status, passed, missing, list(dict.fromkeys(unsure))


def match(qual_text, pref_text, profile, edu_cond="", recrut_se=""):
    """status: ok(지원 가능) / no(지원 불가) / check(확인 필요) / none(판단할 정보 없음)
    분야별 자격이 있으면 fields에 분야마다 결과를 담고, 공고 결과는 가장 좋은 분야 기준."""
    common, fields, preferred = parse(qual_text or "", pref_text or "")
    base = _structured(edu_cond, recrut_se, profile)
    field_results = []
    for name, sec in fields:
        st, passed, missing, unsure = _evaluate([common, sec], base, profile)
        field_results.append({"name": name, "status": st, "passed": passed, "missing": missing, "unsure": unsure})
    if field_results:
        best = min(field_results, key=lambda f: STATUS_ORDER[f["status"]])
        status, passed, missing, unsure = best["status"], best["passed"], best["missing"], best["unsure"]
    else:
        status, passed, missing, unsure = _evaluate([common], base, profile)
        if status == "ok" and not base and not common["req"] and not (qual_text or "").strip():
            status = "none"  # 학력·구분 정보도, 지원자격 글도 없음
    items = [_check(c, profile) for c in preferred]
    return {"status": status, "passed": passed, "missing": missing, "unsure": unsure,
            "fields": field_results, "prefs": items, "met": sum(ok for ok, _ in items), "total": len(items)}


STATUS_ORDER = {"ok": 0, "check": 1, "none": 2, "no": 3}


def sort_key(m):
    """지원 가능 → 확인 필요 → 정보 없음 → 불가, 같은 그룹은 우대 충족률 높은 순"""
    return STATUS_ORDER[m["status"]], -(m["met"] / m["total"] if m["total"] else 0)


def clean_profile(raw):
    """브라우저(쿠키·폼)에서 온 값이라 검증: 아는 자격증·학력만, 숫자는 범위 안으로."""
    raw = raw if isinstance(raw, dict) else {}

    def num(v, hi):
        try:
            return max(0, min(int(v), hi))
        except (TypeError, ValueError):
            return 0

    certs = raw.get("certs")
    return {
        "certs": sorted(c for c in (certs if isinstance(certs, list) else []) if c in CERTS),
        "toeic": num(raw.get("toeic"), 990),
        "career": num(raw.get("career"), 50),
        "edu": raw.get("edu") if raw.get("edu") in EDU_LEVELS else "",
    }
