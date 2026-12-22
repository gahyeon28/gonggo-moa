"""공고의 지원자격·우대조건 문장을 읽고, 내 스펙으로 얼마나 충족하는지 계산.

규칙 기반: 자격증 이름 사전 + TOEIC 점수 / 경력 연수 패턴.
- 지원자격(qual_text)의 각 줄 = 필수 조건. 단, '우대·가점·가산'이 들어간 줄은 우대 조건으로 봄
- 우대조건(pref_text)의 각 줄 = 우대 조건
- 한 줄에 자격증이 여러 개면 '그중 하나만 있으면 됨'(예: "A, B 중 1개 이상")으로 봄
"""
import re
from functools import lru_cache

# 정식 이름 → 공고 문장에서 찾을 패턴
CERTS = {
    "정보처리기사": r"정보처리\s*기사",
    "정보처리산업기사": r"정보처리\s*산업\s*기사",
    "정보보안기사": r"정보보안\s*기사",
    "정보통신기사": r"정보통신\s*기사",
    "빅데이터분석기사": r"빅데이터\s*분석\s*기사",
    "전자계산기조직응용기사": r"전자계산기\s*조직\s*응용\s*기사",
    "네트워크관리사": r"네트워크\s*관리사",
    "리눅스마스터": r"리눅스\s*마스터",
    "SQLD": r"(?<![A-Za-z])SQLD(?![A-Za-z])|SQL\s*개발자",
    "SQLP": r"(?<![A-Za-z])SQLP(?![A-Za-z])|SQL\s*전문가",
    "ADsP": r"(?<![A-Za-z])ADsP(?![A-Za-z])|데이터\s*분석\s*준전문가",
    "ADP": r"(?<![A-Za-z])ADP(?![A-Za-z])|데이터\s*분석\s*전문가",
    "컴퓨터활용능력 1급": r"컴(퓨터)?\s*활(용\s*능력)?\s*1\s*급",
    "컴퓨터활용능력 2급": r"컴(퓨터)?\s*활(용\s*능력)?\s*2\s*급",
    "사무자동화산업기사": r"사무\s*자동화\s*산업\s*기사",
    "전기기사": r"전기\s*기사",
    "전자기사": r"전자\s*기사",
}
_CERT_RE = {name: re.compile(p, re.I) for name, p in CERTS.items()}

PREF_WORDS = re.compile(r"우대|가점|가산")
NO_LIMIT = re.compile(r"제한\s*없음|무관")
TOEIC = re.compile(r"(?:TOEIC|토익)(?!\s*(?:스피킹|speaking))\D{0,10}?(\d{3})\s*점", re.I)
CAREER = re.compile(r"경력\s*(\d+)\s*년\s*이상")
# shortcut: 아래 표현은 규칙으로 판단하지 않고 '확인 필요'로 넘김. 실제 공고를 보며 처리 가능한 표현을 늘릴 것
UNSURE = re.compile(r"자격|기사|어학|외국어|토익\s*스피킹|TOEIC\s*Speaking|OPIc|오픽|TEPS|텝스|면허", re.I)


def _lines(text):
    return [ln.strip(" -·•*\t") for ln in (text or "").splitlines() if ln.strip(" -·•*\t")]


def _conditions(line):
    """한 줄에서 판단 가능한 조건들을 뽑음: ('cert', (이름들)), ('toeic', 점수), ('career', 연수)"""
    conds = []
    certs = tuple(n for n, r in _CERT_RE.items() if r.search(line))
    if certs:
        conds.append(("cert", certs))
    if m := TOEIC.search(line):
        conds.append(("toeic", int(m.group(1))))
    if m := CAREER.search(line):
        conds.append(("career", int(m.group(1))))
    return conds


@lru_cache(maxsize=4096)
def parse(qual_text, pref_text):
    """공고 문장 → (필수 조건, 우대 조건, 판단 못 한 필수 문장). 같은 공고는 캐시."""
    required, preferred, unsure = [], [], []
    for ln in _lines(qual_text):
        conds = _conditions(ln)
        if PREF_WORDS.search(ln):
            preferred += conds
        elif conds:
            required += conds
        elif not NO_LIMIT.search(ln) and UNSURE.search(ln):
            unsure.append(ln)
    for ln in _lines(pref_text):
        preferred += _conditions(ln)
    return tuple(required), tuple(preferred), tuple(unsure)


def _check(cond, profile):
    """(충족 여부, 화면에 보일 이름)"""
    kind, val = cond
    if kind == "cert":
        return bool(set(val) & set(profile["certs"])), " / ".join(val)
    if kind == "toeic":
        return profile["toeic"] >= val, f"TOEIC {val}점 이상"
    return profile["career"] >= val, f"경력 {val}년 이상"


def match(qual_text, pref_text, profile):
    """status: ok(지원 가능) / no(지원 불가) / check(확인 필요) / none(자격 정보 없음)"""
    if not (qual_text or pref_text):
        return {"status": "none", "passed": [], "missing": [], "unsure": [], "prefs": [], "met": 0, "total": 0}
    required, preferred, unsure = parse(qual_text or "", pref_text or "")
    checked = [_check(c, profile) for c in required]
    passed = [label for ok, label in checked if ok]
    missing = [label for ok, label in checked if not ok]
    items = [_check(c, profile) for c in preferred]
    status = "no" if missing else "check" if unsure else "ok"
    return {"status": status, "passed": passed, "missing": missing, "unsure": list(unsure), "prefs": items,
            "met": sum(ok for ok, _ in items), "total": len(items)}


STATUS_ORDER = {"ok": 0, "check": 1, "none": 2, "no": 3}


def sort_key(m):
    """지원 가능 → 확인 필요 → 정보 없음 → 불가, 같은 그룹은 우대 충족률 높은 순"""
    return STATUS_ORDER[m["status"]], -(m["met"] / m["total"] if m["total"] else 0)


def clean_profile(raw):
    """브라우저(쿠키·폼)에서 온 값이라 검증: 아는 자격증만, 숫자는 범위 안으로."""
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
    }
