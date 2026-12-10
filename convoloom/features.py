
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Dict, List, Tuple

from .hashutil import normalize_text
from .models import Session

TOKEN_RE = re.compile(r"[\w\u4e00-\u9fff]+", re.UNICODE)
STEP_RE = re.compile(r"(?:^|\n)\s*(?:\d+[.)]|[-*] |首先|然后|接着|最后|先|再)\s*", re.M)
OUTCOME_POS = re.compile(r"\b(done|fixed|works|passed|success|完成|通过|修好|成功)\b", re.I)
OUTCOME_NEG = re.compile(r"\b(error|exception|failed|traceback|失败|报错)\b", re.I)


def char_ngrams(text: str, n: int = 2) -> List[str]:
    t = normalize_text(text)
    if not t:
        return []
    # mix word tokens and char bigrams for CJK
    toks = TOKEN_RE.findall(t)
    grams = []
    for tok in toks:
        if len(tok) <= 2:
            grams.append(tok)
        else:
            grams.extend(tok[i : i + n] for i in range(len(tok) - n + 1))
    return grams


def build_tfidf(sessions: List[Session]) -> Dict[str, Dict[str, float]]:
    """Return session_id -> term -> tfidf weight for user_text."""
    docs = {s.session_id: char_ngrams(s.user_text) for s in sessions}
    df: Counter[str] = Counter()
    tfs: Dict[str, Counter[str]] = {}
    for sid, grams in docs.items():
        tf = Counter(grams)
        tfs[sid] = tf
        for term in tf:
            df[term] += 1
    N = max(1, len(docs))
    out: Dict[str, Dict[str, float]] = {}
    for sid, tf in tfs.items():
        total = sum(tf.values()) or 1
        weights = {}
        for term, c in tf.items():
            idf = math.log((N + 1) / (df[term] + 1)) + 1.0
            weights[term] = (c / total) * idf
        out[sid] = weights
    return out


def cosine(a: Dict[str, float], b: Dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    keys = set(a) & set(b)
    if not keys:
        return 0.0
    num = sum(a[k] * b[k] for k in keys)
    da = math.sqrt(sum(v * v for v in a.values()))
    db = math.sqrt(sum(v * v for v in b.values()))
    if da == 0 or db == 0:
        return 0.0
    return num / (da * db)


def jaccard(a: List[str], b: List[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 0.0
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def structure_score(session: Session) -> float:
    text = session.user_text or ""
    steps = len(STEP_RE.findall(text))
    toolish = sum(1 for m in session.messages if m.role == "tool")
    return min(1.0, 0.15 * steps + 0.05 * toolish + (0.2 if session.user_turn_count >= 3 else 0.0))


def outcome_score(session: Session) -> float:
    # look at last few assistant messages
    asst = [m.text for m in session.messages if m.role == "assistant"]
    if not asst:
        return 0.0
    tail = "\n".join(asst[-3:])
    pos = 1.0 if OUTCOME_POS.search(tail) else 0.0
    neg = 1.0 if OUTCOME_NEG.search(tail) else 0.0
    if pos and not neg:
        return 1.0
    if pos and neg:
        return 0.5
    if neg:
        return 0.1
    return 0.3 if session.user_turn_count >= 2 else 0.0
