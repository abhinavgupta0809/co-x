"""Offline provider: deterministic rules, stdlib only, no network.

Nothing here pretends to be a language model. Embeddings are hashed bags of
words, graph extraction is pattern matching, and briefs are built only from
sentences copied out of the evidence.
"""

import hashlib
import math
import re

MODEL_LABEL = "offline-rules-v1"

OFFLINE_COMPLETION = (
    "Offline mode: no language model is connected, so this prompt was not sent "
    "anywhere. Set OPENAI_API_KEY (and COX_PROVIDER=openai) to use OpenAI."
)
EMBEDDING_DIMS = 384

_WORD = re.compile(r"[a-z0-9]+")

_STOPWORDS = frozenset("""
a an and are as at be been but by can could did do does for from had has have
he her his i if in into is it its me my no not of on or our she so that the
their them then there these they this to us was we were what when where which
who whom why will with would you your
""".split())


def _tokens(text: str) -> list[str]:
    words = []

    for word in _WORD.findall(text.casefold()):
        if word in _STOPWORDS or len(word) < 2:
            continue
        # Light stemming so "shipments"/"shipment" and "estimates"/"estimate" meet.
        if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        words.append(word)

    return words


def _bucket(token: str) -> int:
    # hashlib, not hash(): Python's hash() is salted per process.
    digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big") % EMBEDDING_DIMS


def _embed_one(text: str) -> list[float]:
    vector = [0.0] * EMBEDDING_DIMS

    for token in _tokens(text):
        vector[_bucket(token)] += 1.0

    norm = math.sqrt(sum(x * x for x in vector))

    if norm == 0:
        return vector

    return [x / norm for x in vector]


class OfflineProvider:
    name = "offline"
    model = MODEL_LABEL

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [_embed_one(text) for text in texts]

    def complete(self, prompt: str) -> str:
        return OFFLINE_COMPLETION

    def extract_graph(self, chunk):
        return _extract(chunk)

    def write_break_queries(self, schema_text, metric, baseline, values, day) -> list:
        """No model offline: nothing written, so the break dashboard always
        uses the closest saved queries."""
        return []

    def synthesize(self, question: str, evidence: list[dict], context: dict | None = None) -> dict:
        brief = _synthesize(question, evidence)
        if context is None:
            return brief
        covered, pin_ids = _covered(question, evidence, context)
        brief["covered"] = covered
        brief["cited_chunk_ids"] = brief["cited_chunk_ids"] + pin_ids
        return brief


# ---------------------------------------------------------------------------
# Sentences
#
# Every quote the offline provider returns is an exact substring of the text it
# came from, so the frontend can highlight it in the source chunk. PDF text
# wraps mid-sentence, so a line that ends without punctuation and is followed
# by a lowercase line is treated as a continuation (the span keeps its "\n").
# ---------------------------------------------------------------------------

_LINE = re.compile(r"[^\n]+")
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")
_BULLET = re.compile(r"^[\s\-•*]+")


def _sentences(text: str) -> list[tuple[int, str]]:
    """Return (start offset, sentence) pairs. Each sentence == text[start:start+len]."""
    lines = [m.span() for m in _LINE.finditer(text) if m.group().strip()]
    blocks = []

    for start, end in lines:
        if blocks:
            prev_start, prev_end = blocks[-1]
            gap = text[prev_end:start]
            prev_line = text[prev_start:prev_end].rstrip()
            next_line = text[start:end].lstrip()
            continues = (
                gap.count("\n") == 1
                and prev_line[-1:] not in ".!?:)"
                and not _BULLET.match(text[prev_start:prev_end].strip() + " ")
                and next_line[:1].islower()
            )
            if continues:
                blocks[-1] = (prev_start, end)
                continue
        blocks.append((start, end))

    sentences = []

    for block_start, block_end in blocks:
        block = text[block_start:block_end]
        offset = 0

        for part in _SENTENCE_BREAK.split(block):
            index = block.index(part, offset)
            offset = index + len(part)
            bullet = _BULLET.match(part)
            lead = bullet.end() if bullet else 0
            sentence = part[lead:].rstrip()
            if sentence:
                sentences.append((block_start + index + lead, sentence))

    return sentences


# ---------------------------------------------------------------------------
# Graph extraction rules
# ---------------------------------------------------------------------------

RULE_CONFIDENCE = 0.5
PATTERN_CONFIDENCE = 0.6   # explicit patterns like "Maya Chen (Program Lead)"

_MONTHS = (
    "January|February|March|April|May|June|July|August|"
    "September|October|November|December"
)
_DATE = re.compile(rf"\b(?:{_MONTHS}) \d{{1,2}}(?:, \d{{4}})?\b")
_BY_DATE = re.compile(rf"\bby (?:{_MONTHS}) \d{{1,2}}\b")

_PERSON_WITH_ROLE = re.compile(r"\b([A-Z][a-z]+ [A-Z][a-z]+) \(([^)]+)\)")
_PERSON_LINE_OWNER = re.compile(r"^([A-Z][a-z]+ [A-Z][a-z]+):", re.MULTILINE)
_FULL_NAME = re.compile(r"^[A-Z][a-z]+ [A-Z][a-z]+$")
_EMAIL_NAME = re.compile(r"^([a-z]+)\.([a-z]+)@")
_SPEAKER = re.compile(r"^([A-Z][a-z]+):\s")

_PROJECT = re.compile(r"\bProject ([A-Z][a-z]+)\b")
_PROJECT_BARE = re.compile(r"\b([A-Z][a-z]+) (?:infotainment|pilot|display|controller|review)\b")

_SUPPLIER_PATTERNS = (
    re.compile(r"\b[Ss]uppliers? ([A-Z][a-z]{2,})\b"),
    re.compile(r"\b([A-Z][a-z]{2,}) [Ss]upplier\b"),
    re.compile(
        r"\b([A-Z][a-z]{2,})(?:'s|’s)? "
        r"(?:sent|says|said|has|is checking|currently expects|expects|email)\b"
    ),
)

_MEETING_TITLE = re.compile(r"^Meeting: (.+)$", re.MULTILINE)

# Capitalized words that start sentences or name roles, never organizations.
_NOT_A_NAME = frozenset("""
The They We It This That These Those Our Their No Not If Then With Does Did Keep
Good Let Lets Please For Project Meeting Supplier Suppliers Written Update
Manager Lead Contact Date Attendees Synthetic Partial Open Key Schedule Decision
""".split()) | frozenset(_MONTHS.split("|"))

_GENERIC_MAILBOX = frozenset({"supplier", "contact", "team", "info", "admin", "support", "noreply"})

_COMMITMENT = re.compile(r"\b(?:will|owns?)\b", re.IGNORECASE)
_DECISION = re.compile(r"\bdecid|\bdecision\b", re.IGNORECASE)
_ESTIMATE = re.compile(r"\bexpect|\bestimate|\bshipment\b", re.IGNORECASE)


def _word(name: str) -> re.Pattern:
    return re.compile(rf"(?<!\w){re.escape(name)}(?!\w)")


def _author_name(author: str | None) -> str | None:
    if not author:
        return None
    if _FULL_NAME.match(author):
        return author
    match = _EMAIL_NAME.match(author)
    if match and not ({match.group(1), match.group(2)} & _GENERIC_MAILBOX):
        return f"{match.group(1).title()} {match.group(2).title()}"
    return None


def _people(text: str, author: str | None = None) -> list[str]:
    """Full names of people this text names: "Maya Chen (Program Lead)",
    action lines like "Leo Martinez: obtain ...", and the author if a person."""
    people = [name for name, _ in _PERSON_WITH_ROLE.findall(text)]
    people += _PERSON_LINE_OWNER.findall(text)
    if author:
        people.append(author)
    return list(dict.fromkeys(people))


def _extract(chunk) -> "GraphExtraction":
    from app.graph.models import Entity, GraphExtraction, Relationship

    text = chunk.text
    entities: dict[str, Entity] = {}

    def add(name: str, entity_type: str, description: str = "") -> None:
        if name not in entities:
            entities[name] = Entity(name=name, entity_type=entity_type, description=description)
        elif description and not entities[name].description:
            entities[name].description = description

    # People
    author = _author_name(chunk.author)
    people = _people(text, author)
    roles = dict(_PERSON_WITH_ROLE.findall(text))
    for name in people:
        add(name, "Person", roles.get(name, ""))

    first_names = {}
    for name in people:
        first_names.setdefault(name.split()[0], []).append(name)
    by_first = {first: names[0] for first, names in first_names.items() if len(names) == 1}
    name_parts = {part for name in people for part in name.split()}

    # Project
    project_words = set(_PROJECT.findall(text))
    for word in _PROJECT_BARE.findall(text):
        if word not in _NOT_A_NAME and word not in name_parts:
            project_words.add(word)
    projects = {word: f"Project {word}" for word in project_words}
    for name in projects.values():
        add(name, "Project")

    # Supplier
    suppliers = []
    for pattern in _SUPPLIER_PATTERNS:
        for word in pattern.findall(text):
            if word in _NOT_A_NAME or word in name_parts or word in project_words:
                continue
            suppliers.append(word)
    suppliers = list(dict.fromkeys(suppliers))
    for name in suppliers:
        add(name, "Supplier")

    # Component
    if re.search(r"\bdisplay controller\b", text, re.IGNORECASE):
        component = "Display Controller"
    elif re.search(r"\bcontroller\b", text, re.IGNORECASE):
        component = "Controller"
    else:
        component = None
    if component:
        add(component, "Component")

    # Meeting
    meeting_match = _MEETING_TITLE.search(text)
    meeting = meeting_match.group(1).strip() if meeting_match else None
    if meeting:
        add(meeting, "Meeting")

    # Dates, as written (no invented years)
    for date in _DATE.findall(text):
        add(date, "Date")

    relationships: dict[tuple, Relationship] = {}

    def relate(source, relationship, target, evidence, confidence=RULE_CONFIDENCE):
        if source == target or source not in entities or target not in entities:
            return
        key = (source, relationship, target, evidence)
        relationships.setdefault(key, Relationship(
            source_entity=source,
            relationship=relationship,
            target_entity=target,
            evidence=evidence,
            source_chunk_id=chunk.id,
            confidence=confidence,
        ))

    main_project = next(iter(sorted(projects.values())), None)

    for start, sentence in _sentences(text):
        line_start = text.rfind("\n", 0, start) + 1
        line = text[line_start:]
        speaker_match = _SPEAKER.match(line)
        speaker = by_first.get(speaker_match.group(1)) if speaker_match else None
        if speaker is None and speaker_match:
            speaker = next((p for p in people if p.split()[0] == speaker_match.group(1)), None)

        # Speaker prefixes ("Leo: ...") are not mentions.
        body = sentence
        if speaker_match and start == line_start:
            body = sentence[speaker_match.end():]

        mentioned_people = [
            name for name in people
            if _word(name).search(body)
            or (name.split()[0] in by_first and _word(name.split()[0]).search(body))
        ]
        mentioned_projects = [
            full for word, full in projects.items() if _word(word).search(sentence)
        ]
        mentioned_suppliers = [s for s in suppliers if _word(s).search(sentence)]
        dates = _DATE.findall(sentence)
        is_question = sentence.rstrip().endswith("?")

        # Attendance and meeting topic
        if meeting and sentence.startswith("Attendees:"):
            for name in _PERSON_WITH_ROLE.findall(sentence):
                relate(name[0], "ATTENDED", meeting, sentence, PATTERN_CONFIDENCE)
            continue
        if meeting and sentence.startswith("Meeting:"):
            for project in mentioned_projects:
                relate(meeting, "ABOUT", project, sentence, PATTERN_CONFIDENCE)
            continue

        # Commitments: "I will ...", "Leo owns ...", "... by November 5",
        # or an action line "Leo Martinez: obtain ...".
        owner_line = _PERSON_LINE_OWNER.match(sentence)
        commitment = not is_question and (
            _COMMITMENT.search(body) or _BY_DATE.search(body) or owner_line
        )
        actors = []
        if commitment:
            if owner_line:
                actors = [owner_line.group(1)]
            elif mentioned_people:
                actors = mentioned_people
            elif re.search(r"\bI\b", body):
                actors = [p for p in (speaker or author,) if p]

        for actor in actors:
            for date in dates:
                relate(actor, "OWNS_ACTION_DUE", date, sentence)
            for supplier in mentioned_suppliers:
                relate(actor, "FOLLOWS_UP_WITH", supplier, sentence)
            if not dates and not mentioned_suppliers and _DECISION.search(body) and main_project:
                relate(actor, "OWNS_DECISION_ON", main_project, sentence)

        # Supplier dates: a response promised "by <date>", or a shipment estimate.
        for supplier in mentioned_suppliers:
            if not actors:
                for date in dates:
                    if _BY_DATE.search(sentence):
                        relate(supplier, "RESPONSE_DUE_BY", date, sentence)
                    elif _ESTIMATE.search(sentence):
                        relate(supplier, "ESTIMATES_SHIPMENT_ON", date, sentence)
            if component and re.search(r"\bcontroller\b", sentence, re.IGNORECASE):
                relate(supplier, "SUPPLIES", component, sentence)
            for project in mentioned_projects:
                relate(project, "HAS_SUPPLIER", supplier, sentence)
            if main_project and re.search(r"\bdepends on\b", sentence):
                relate(main_project, "DEPENDS_ON", supplier, sentence)

        # Working target date. "target" is kept in the name: it is not a commitment.
        # "As of November 2" and "dated November 2" are reference dates, not targets.
        if main_project and not is_question and re.search(r"\btarget\b", sentence):
            for match in _DATE.finditer(sentence):
                if re.search(r"(?:as of|dated)\s*$", sentence[:match.start()], re.IGNORECASE):
                    continue
                relate(main_project, "HAS_WORKING_TARGET", match.group(), sentence)

    return GraphExtraction(
        entities=list(entities.values()),
        relationships=list(relationships.values()),
    )


# ---------------------------------------------------------------------------
# Extractive synthesis
#
# Hard rule: every string returned is either a sentence copied verbatim from
# the evidence or one of the fixed OFFLINE_* template lines below. Nothing is
# paraphrased, so the offline brief cannot invent a decision or a fact.
# ---------------------------------------------------------------------------

OFFLINE_ANSWER = (
    "Offline mode: no language model is connected, so this brief only quotes "
    "the most relevant sentences from the sources, word for word."
)
OFFLINE_NO_EVIDENCE = (
    "Offline mode: no language model is connected, and no evidence was retrieved "
    "for this question, so there is nothing to quote."
)

MAX_KEY_POINTS = 5
MAX_RISKS = 5
MAX_ACTIONS = 6
ANSWER_QUOTES = 2

_HEADER = re.compile(r"^(?:Meeting|Date|Attendees|Meeting outcome|Update date)\b.*:|:$")
# Titles and headings ("Project Orion — Infotainment Pilot Brief") have no
# closing punctuation; real sentences do.
_CLOSED = re.compile(r"[.!][\"'’”)\]]*$")
# "may" is matched lowercase only, so the month "May" isn't read as a risk.
_RISK = re.compile(
    r"(?i:\bat risk\b|\bdelay|\bnot (?:a )?guaranteed\b|\bestimate)|\bmay\b",
)
_FIRST_PERSON_COMMITMENT = re.compile(r"\bI(?: will|'ll|’ll)\b")


def _quotable(sentence: str) -> bool:
    return (
        not _HEADER.search(sentence)
        and _CLOSED.search(sentence.rstrip()) is not None
        and len(sentence.split()) >= 4
    )


def _owned_commitment(sentence: str, people: list[str]) -> bool:
    """An action is a commitment someone owns: "I will ...", "Leo owns ...",
    "Priya will ... by <date>", or an action line "Leo Martinez: obtain ...".
    A supplier estimate ("the shipment will leave ...") is not one."""
    if _FIRST_PERSON_COMMITMENT.search(sentence):
        return True

    owner_line = _PERSON_LINE_OWNER.match(sentence)
    if owner_line and owner_line.group(1) in people:
        return True

    names = {part for name in people for part in (name, name.split()[0])}
    for name in names:
        if re.search(rf"(?<!\w){re.escape(name)}(?:'s)? (?:owns?|will)\b", sentence):
            return True

    return False


def _pick(ranked: list[tuple], limit: int, per_source: int = 2) -> list[tuple]:
    """Take the best `limit` candidates, but let no single evidence item take
    more than `per_source` slots until every item has had its turn."""
    picked, overflow, counts = [], [], {}

    for candidate in ranked:
        rank = candidate[1]
        if counts.get(rank, 0) < per_source:
            picked.append(candidate)
            counts[rank] = counts.get(rank, 0) + 1
        else:
            overflow.append(candidate)

    chosen = picked[:limit]
    chosen += overflow[: limit - len(chosen)]
    order = {id(c): i for i, c in enumerate(ranked)}
    return sorted(chosen, key=lambda c: order[id(c)])


def _dedupe_key(sentence: str) -> str:
    body = _SPEAKER.sub("", sentence)
    return " ".join(body.casefold().split())


def _synthesize(question: str, evidence: list[dict]) -> dict:
    question_tokens = set(_tokens(question))

    # (score, evidence rank, position, sentence, evidence index)
    candidates = []
    seen = set()

    owned = set()   # ids of candidates that are owned commitments

    for rank, item in enumerate(evidence):
        text = item.get("text") or ""
        people = _people(text)
        for position, (_, sentence) in enumerate(_sentences(text)):
            if not _quotable(sentence):
                continue
            key = _dedupe_key(sentence)
            if key in seen:
                continue
            seen.add(key)
            score = len(question_tokens & set(_tokens(sentence)))
            candidate = (score, rank, position, sentence)
            candidates.append(candidate)
            if _owned_commitment(sentence, people):
                owned.add(id(candidate))

    if not candidates:
        return {
            "answer": OFFLINE_NO_EVIDENCE,
            "key_points": [],
            "risks": [],
            "action_items": [],
            "sources": [],
            "cited_chunk_ids": [],
        }

    by_relevance = sorted(candidates, key=lambda c: (-c[0], c[1], c[2]))

    key_points = _pick([c for c in by_relevance if c[0] > 0], MAX_KEY_POINTS)
    if not key_points:
        key_points = _pick(sorted(candidates, key=lambda c: (c[1], c[2])), 3, per_source=1)

    risks = _pick([c for c in by_relevance if _RISK.search(c[3])], MAX_RISKS)
    actions = _pick([c for c in by_relevance if id(c) in owned], MAX_ACTIONS)

    used_ranks = sorted({c[1] for c in key_points + risks + actions})
    cited_chunk_ids = list(dict.fromkeys(
        evidence[rank]["chunk_id"] for rank in used_ranks if evidence[rank].get("chunk_id")
    ))
    sources = list(dict.fromkeys(
        evidence[rank].get("label") or evidence[rank].get("source") or evidence[rank]["chunk_id"]
        for rank in used_ranks
    ))

    quotes = " ".join(c[3] for c in key_points[:ANSWER_QUOTES])

    return {
        "answer": f"{OFFLINE_ANSWER} {quotes}",
        "key_points": [c[3] for c in key_points],
        "risks": [c[3] for c in risks],
        "action_items": [c[3] for c in actions],
        "sources": sources,
        "cited_chunk_ids": cited_chunk_ids,
    }


# ---------------------------------------------------------------------------
# Covered (chat only)
#
# With no model to judge, "covered" is a word-overlap threshold: one evidence
# item, or one pin, must hold at least COVER_SHARE of the question's content
# words (and at least COVER_MIN of them). Thread messages never count, so a
# person saying something doesn't make it covered. Measured on the answer key:
# whole items at 0.6 cover 13 of 15 once the pieces are shared; single
# sentences cover far fewer. Word overlap can't tell "what" from "why": for
# q-01 no threshold or cause-word rule separates before sharing from after
# (0.7 leaves it uncovered both times), so offline can say covered where a
# model would say the reason isn't there.
# ---------------------------------------------------------------------------

COVER_SHARE = 0.6
COVER_MIN = 2
# A why question: the numbers ("data" items) never cover it (spec 13).
_WHY = re.compile(r"\bwhy\b|\bcaus|\breasons?\b|\bhow come\b|\bexplain", re.IGNORECASE)
# Question words that say nothing about the topic. Kept out of _STOPWORDS,
# which also shapes the shipped offline embeddings.
_QUESTION_ONLY = frozenset("about after before how any anyone anything else tell know".split())


def _covered(question: str, evidence: list[dict], context: dict) -> tuple[bool, list[str]]:
    """(covered, ids of the pins that cover it)."""
    question_tokens = set(_tokens(question)) - _QUESTION_ONLY
    if not question_tokens:
        return False, []
    needed = max(COVER_MIN, math.ceil(len(question_tokens) * COVER_SHARE))
    if _WHY.search(question):
        evidence = [item for item in evidence if item.get("source") != "data"]

    def hits(text: str | None) -> bool:
        return len(question_tokens & set(_tokens(text or ""))) >= needed

    pin_ids = [pin["id"] for pin in context.get("pins", []) if pin.get("id") and hits(pin.get("text"))]
    covered = bool(pin_ids) or any(hits(item.get("text")) for item in evidence)
    return covered, pin_ids
