"""Fuzzy matching of question words to schema columns and categorical values (rapidfuzz).

No LLM involved. Results are used two ways: hints inside the prompt, and a clarifying question
when a term truly matches several columns of the same kind (e.g. "date" with order_date and
ship_date). Matching is deliberately conservative: it only ever adds hints or asks, never
rewrites the question.
"""
import re
from dataclasses import dataclass, field
from typing import Literal

from rapidfuzz import fuzz

from app.models import ColumnProfile, DatasetProfile

COLUMN_MATCH_THRESHOLD = 85.0  # single word vs column-name token
BIGRAM_MATCH_THRESHOLD = 90.0  # two words vs a multi-word column name
VALUE_MATCH_THRESHOLD = 90.0  # question words vs a categorical value
AMBIGUITY_MARGIN = 3.0  # candidates within this many points of the best are "tied"
MAX_NGRAM = 3  # longest phrase tried when matching categorical values

# Dropped everywhere: carry no meaning for matching.
FUNCTION_WORDS = {
    "a", "an", "the", "of", "for", "in", "on", "at", "by", "per", "to", "from", "with", "and",
    "or", "but", "is", "was", "were", "are", "be", "been", "had", "has", "have", "did", "do",
    "does", "what", "which", "who", "whom", "whose", "how", "when", "where", "why", "show",
    "me", "list", "give", "tell", "any", "all", "each", "every", "over", "under", "than",
    "then", "that", "this", "these", "those", "it", "its", "their", "there", "as", "vs",
    "versus", "compare", "compared", "between", "within", "during", "our", "my", "your",
    "can", "could", "would", "should", "please", "also", "if", "not", "no",
}
# Analytics/time words: matched only when they equal a full column name (e.g. a column "month"),
# never fuzzily, and never reported as ambiguous.
GENERIC_WORDS = {
    "total", "sum", "count", "average", "avg", "mean", "number", "top", "bottom", "best",
    "worst", "most", "least", "highest", "lowest", "biggest", "largest", "smallest",
    "greatest", "first", "last", "next", "previous", "month", "months", "year", "years",
    "week", "weeks", "day", "days", "quarter", "quarters", "growth", "drop", "change",
    "trend", "increase", "decrease", "many", "much", "amount", "value", "values", "percent",
    "percentage", "rate", "ratio", "overall",
}


@dataclass(frozen=True)
class ColumnMatch:
    term: str  # as the user typed it
    column: str
    score: float


@dataclass(frozen=True)
class ValueMatch:
    term: str
    column: str
    value: str
    score: float


@dataclass(frozen=True)
class Ambiguity:
    kind: Literal["column", "value"]
    term: str
    options: list[str]  # column names, or "<column> <value>" for value ambiguities
    question: str  # the clarifying question to show the user


@dataclass
class MatchResult:
    columns: list[ColumnMatch] = field(default_factory=list)
    values: list[ValueMatch] = field(default_factory=list)
    ambiguities: list[Ambiguity] = field(default_factory=list)


@dataclass(frozen=True)
class _ColumnInfo:
    name: str
    key: str  # normalized full name, e.g. "total_revenue"
    kind: str
    tokens: tuple[str, ...]  # normalized name parts, e.g. ("total", "revenue")
    phrase: str  # "total revenue"
    squashed: str  # "totalrevenue"


def _norm(word: str) -> str:
    """Lowercase and strip a plural 's' so 'orders' == 'order' and 'categories' == 'category'."""
    word = word.lower()
    if len(word) > 3 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _column_info(col: ColumnProfile) -> _ColumnInfo:
    tokens = tuple(_norm(t) for t in col.name.lower().split("_") if t)
    return _ColumnInfo(
        name=col.name,
        key=_norm(col.name),
        kind=col.kind,
        tokens=tokens,
        phrase=" ".join(tokens),
        squashed="".join(tokens),
    )


def _token_score(term: str, token: str) -> float:
    if term == token:
        return 100.0
    if len(term) >= 3 and token.startswith(term):
        return 92.0  # abbreviation: "rev" -> "revenue"
    if len(term) >= 4 and len(token) >= 4:
        return float(fuzz.ratio(term, token))  # typo: "revnue" -> "revenue"
    return 0.0


def _value_key(value: str) -> str:
    """'Home & Kitchen' -> 'home kitchen' (punctuation and 'and' dropped, plurals stripped)."""
    words = [_norm(w) for w in re.findall(r"[a-z0-9]+", value.lower())]
    return " ".join(w for w in words if w != "and")


def _value_score(term_key: str, value_key: str) -> float:
    if term_key == value_key:
        return 100.0
    if len(term_key) >= 5 and len(value_key) >= 5:
        return float(fuzz.ratio(term_key, value_key))
    return 0.0


def _join_options(options: list[str]) -> str:
    if len(options) == 1:
        return options[0]
    return ", ".join(options[:-1]) + " or " + options[-1]


def _match_column_phrases(raw, words, columns, result, consumed) -> None:
    """Two-word terms vs multi-word column names ('order date' -> order_date)."""
    multi = [c for c in columns if len(c.tokens) >= 2]
    for i in range(len(words) - 1):
        if i in consumed or i + 1 in consumed:
            continue
        if words[i] in FUNCTION_WORDS or words[i + 1] in FUNCTION_WORDS:
            continue
        phrase = f"{words[i]} {words[i + 1]}"
        scored = [(float(fuzz.ratio(phrase, c.phrase)), c) for c in multi]
        if not scored:
            continue
        best, col = max(scored, key=lambda pair: pair[0])
        if best >= BIGRAM_MATCH_THRESHOLD:
            result.columns.append(ColumnMatch(f"{raw[i]} {raw[i + 1]}", col.name, best))
            consumed.update((i, i + 1))


def _match_column_words(raw, words, columns, result, consumed) -> None:
    """Single words vs column names, with ambiguity detection."""
    for i, word in enumerate(words):
        if i in consumed or not word or word in FUNCTION_WORDS:
            continue
        exact = [c for c in columns if word == c.key]
        if exact:  # the user typed a full column name: always unambiguous
            result.columns.append(ColumnMatch(raw[i], exact[0].name, 100.0))
            consumed.add(i)
            continue
        if word in GENERIC_WORDS:
            continue

        scored = [
            (max(_token_score(word, t) for t in (*c.tokens, c.squashed)), c) for c in columns
        ]
        candidates = [(s, c) for s, c in scored if s >= COLUMN_MATCH_THRESHOLD]
        if not candidates:
            continue
        best = max(s for s, _ in candidates)
        contenders = [c for s, c in candidates if best - s <= AMBIGUITY_MARGIN]
        for col in contenders:
            result.columns.append(ColumnMatch(raw[i], col.name, best))
        consumed.add(i)

        # Truly ambiguous = several columns of the SAME kind tie (two dates, two prices).
        # Different kinds (order_id vs order_date for "orders") are left to the LLM.
        if len(contenders) > 1 and len({c.kind for c in contenders}) == 1:
            names = [c.name for c in contenders]
            result.ambiguities.append(
                Ambiguity(
                    kind="column",
                    term=raw[i],
                    options=names,
                    question=f'By "{raw[i]}", do you mean {_join_options(names)}?',
                )
            )


def _match_values(raw, words, profile, result, consumed) -> None:
    """Question phrases vs categorical values ('electrnics' -> category = 'Electronics')."""
    keyed = [
        (col.name, value, _value_key(value))
        for col in profile.columns
        if col.kind == "text" and col.distinct_values
        for value in col.distinct_values
    ]
    keyed = [item for item in keyed if item[2]]
    if not keyed:
        return

    matched_columns = {m.column for m in result.columns}
    # "home and kitchen" should equal the value "Home & Kitchen", so drop "and" from the stream.
    stream = [(i, raw[i], w) for i, w in enumerate(words) if w != "and"]

    for n in range(MAX_NGRAM, 0, -1):  # longest phrases first
        for start in range(len(stream) - n + 1):
            window = stream[start : start + n]
            indexes = [i for i, _, _ in window]
            tokens = [w for _, _, w in window]
            if any(i in consumed for i in indexes):
                continue
            if tokens[0] in FUNCTION_WORDS or tokens[-1] in FUNCTION_WORDS:
                continue
            if n == 1 and (tokens[0] in GENERIC_WORDS or not tokens[0]):
                continue

            term_key = " ".join(tokens)
            term_text = " ".join(r for _, r, _ in window)
            best_per_column: dict[str, tuple[float, str]] = {}
            for col_name, value, key in keyed:
                score = _value_score(term_key, key)
                if score >= VALUE_MATCH_THRESHOLD and score > best_per_column.get(
                    col_name, (0.0, "")
                )[0]:
                    best_per_column[col_name] = (score, value)
            if not best_per_column:
                continue

            top = max(score for score, _ in best_per_column.values())
            contenders = {
                col: sv for col, sv in best_per_column.items() if top - sv[0] <= AMBIGUITY_MARGIN
            }
            if len(contenders) > 1:
                # "west region": a column already named in the question settles it.
                narrowed = {c: sv for c, sv in contenders.items() if c in matched_columns}
                contenders = narrowed or contenders

            if len(contenders) == 1:
                col_name, (score, value) = next(iter(contenders.items()))
                result.values.append(ValueMatch(term_text, col_name, value, score))
            else:
                options = [
                    f"{c.name} {contenders[c.name][1]}"
                    for c in profile.columns
                    if c.name in contenders
                ]
                result.ambiguities.append(
                    Ambiguity(
                        kind="value",
                        term=term_text,
                        options=options,
                        question=(
                            f'"{term_text}" appears in more than one column. '
                            f"Which do you mean: {_join_options(options)}?"
                        ),
                    )
                )
            consumed.update(indexes)


def match_question(question: str, profile: DatasetProfile) -> MatchResult:
    raw = re.findall(r"[a-z0-9_]+", question.lower())
    words = [_norm(w) for w in raw]
    columns = [_column_info(c) for c in profile.columns]

    result = MatchResult()
    consumed: set[int] = set()
    _match_column_phrases(raw, words, columns, result, consumed)
    _match_column_words(raw, words, columns, result, consumed)
    _match_values(raw, words, profile, result, consumed)

    # A repeated word can add the same match twice; keep first occurrences, in order.
    result.columns = list(dict.fromkeys(result.columns))
    result.values = list(dict.fromkeys(result.values))
    seen: set[tuple[str, str]] = set()
    unique: list[Ambiguity] = []
    for amb in result.ambiguities:
        if (amb.kind, amb.term) not in seen:
            seen.add((amb.kind, amb.term))
            unique.append(amb)
    result.ambiguities = unique
    return result