"""Automatic narration-script writer.

Turns extracted slide/page structure (title, bullets, speaker notes) into natural spoken narration:
welcome, transitions, flowing sentences instead of bullet fragments, and a closing line.

Engines
  * built-in  : rule-based, instant, offline, no setup (English, Hindi, Marathi phrase packs)
  * local AI  : optional, uses Ollama if it is running (better flow, slower)
  * verbatim  : reads the text exactly as it appears
"""
import re

from . import llm, rag
from .explain import WPM, explain, fit, structured
from .config import LANGS
from .utils import clean

# --------------------------------------------------------------------------- phrase packs
PACKS = {
    "en": dict(
        end=".", oxford=True, join="and",
        welcome="Welcome. This presentation is about {title}.",
        first="Let's begin with {title}.",
        trans=["Now, let's look at {title}.", "Next, we'll talk about {title}.", "Moving on to {title}.",
               "Let's now turn to {title}.", "Another important topic is {title}."],
        last="To wrap up, let's look at {title}.",
        closing="Thank you for watching.",
        list_intro=["Key points include {items}.", "This covers {items}.", "Here we have {items}."],
        ordinals=["First,", "Next,", "Then,", "Also,", "Additionally,", "Finally,"],
        including="including {items}", closing_re=r"\b(thank(s| you)?|questions?|q\s*&\s*a|contact( us)?)\b"),
    "hi": dict(
        end="।", oxford=False, join="और",
        welcome="नमस्कार, स्वागत है। यह प्रस्तुति {title} के बारे में है।",
        first="आइए शुरुआत करते हैं {title} से।",
        trans=["अब बात करते हैं {title} की।", "इसके बाद, {title} पर नज़र डालते हैं।",
               "अब हम देखेंगे {title}।", "आगे बढ़ते हैं {title} की ओर।"],
        last="अंत में, बात करते हैं {title} की।",
        closing="धन्यवाद।",
        list_intro=["मुख्य बिंदु हैं: {items}।", "इसमें शामिल हैं: {items}।", "यहाँ हमारे पास है: {items}।"],
        ordinals=["सबसे पहले,", "इसके बाद,", "फिर,", "साथ ही,", "इसके अलावा,", "अंत में,"],
        including="जिसमें {items} शामिल हैं", closing_re=r"(धन्यवाद|आभार|प्रश्न|सवाल)"),
    "mr": dict(
        end=".", oxford=False, join="आणि",
        welcome="नमस्कार, स्वागत आहे. हे सादरीकरण {title} याविषयी आहे.",
        first="चला, सुरुवात करूया {title} पासून.",
        trans=["आता बोलूया {title} बद्दल.", "यानंतर, {title} पाहूया.",
               "आता आपण पाहूया {title}.", "पुढे जाऊया {title} कडे."],
        last="शेवटी, बोलूया {title} बद्दल.",
        closing="धन्यवाद.",
        list_intro=["मुख्य मुद्दे आहेत: {items}.", "यामध्ये समाविष्ट आहे: {items}.", "येथे आपल्याकडे आहे: {items}."],
        ordinals=["सर्वप्रथम,", "त्यानंतर,", "मग,", "तसेच,", "याशिवाय,", "शेवटी,"],
        including="ज्यामध्ये {items} समाविष्ट आहे", closing_re=r"(धन्यवाद|आभार|प्रश्न)"),
}

COMMON_LOWER = set("the a an it this that these those we our you your they their to in for with on at by of use make "
                   "get be is are can will each every all any some many most more less new first one two".split())

_COMMON_NORMS = [
    (r"https?://\S+|www\.\S+", " "), (r"\S+@\S+\.\S+", " "),
    (r"[•●○▪■►➢✓✔]+", " "), (r"\s+[-–—]\s+", ", "), (r"\s*→\s*", " "), (r"\s+", " "),
]
_EN_NORMS = [(r"\be\.g\.", "for example"), (r"\bi\.e\.", "that is"), (r"\bvs\.?(?=\s)", "versus"),
             (r"\betc\.", "and so on"), (r"\bw/o\b", "without"), (r"\bw/", "with"), (r"&", " and "),
             (r"(\d)\s*%", r"\1 percent")]
_HI_NORMS = [(r"&", " और "), (r"(\d)\s*%", r"\1 प्रतिशत")]
_MR_NORMS = [(r"&", " आणि "), (r"(\d)\s*%", r"\1 टक्के")]
_NORMS = {"en": _EN_NORMS, "hi": _HI_NORMS, "mr": _MR_NORMS}
_LINK = re.compile(r"https?://\S+|www\.\S+|\S+@\S+\.\S+")
_MARKER = re.compile(r"^\s*([\u2022\u25CF\u25CB\u25AA\u25A0\u2023\u2043\u25BA\u27A2\u2713\u2714\-–—*·]+|\d{1,2}[.)]|[a-zA-Z][.)])\s+")


def strip_marker(text: str) -> str:
    return _MARKER.sub("", text).strip()


def normalise(text: str, lang: str) -> str:
    """Make text speakable: remove URLs/emails/bullet glyphs, expand symbols."""
    t = strip_marker(text)
    for pat, rep in _NORMS.get(lang, _EN_NORMS) + _COMMON_NORMS:
        t = re.sub(pat, rep, t, flags=re.I if lang == "en" else 0)
    return t.strip(" ,;:")


# --------------------------------------------------------------------------- text builders
def is_phrase(t: str) -> bool:
    return len(t.split()) <= 4 and not re.search(r"[.!?।]$", t)


def finish(t: str, P: dict) -> str:
    t = t.strip().rstrip(".;,:।")
    if not t:
        return ""
    if re.search(r"[?!]$", t):
        return t
    return t + P["end"]


def cap(t: str) -> str:
    return t[:1].upper() + t[1:] if t else t


def join_list(items: list, P: dict) -> str:
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} {P['join']} {items[1]}"
    sep = ", " if P["oxford"] else ", "
    last_sep = f", {P['join']} " if P["oxford"] else f" {P['join']} "
    return sep.join(items[:-1]) + last_sep + items[-1]


def proper_nouns(deck: dict) -> set:
    """Capitalised words that appear mid-sentence anywhere in the deck (names, products, acronyms)."""
    found = set()
    texts = [t for pg in deck["pages"] for _, t in pg.get("items", [])] + \
            [pg.get("notes", "") for pg in deck["pages"]]
    for t in texts:
        for m in re.finditer(r"(?<=[a-z0-9,;)] )([A-Z][A-Za-z0-9]*)", t):
            found.add(m.group(1))
    return found


def _lower_first(s: str, proper: set = frozenset()) -> str:
    """Lower-case the first letter after a connector ('First, upload...') unless it is a name/acronym."""
    first = re.sub(r"\W+$", "", s.split(" ", 1)[0])
    if not first or first in proper or first.isupper() or any(c.isdigit() for c in first):
        return s
    if first.lower() in COMMON_LOWER or re.fullmatch(r"[A-Z][a-z]+", first):
        return s[:1].lower() + s[1:]
    return s


def _title_text(title: str) -> str:
    return title.strip().rstrip("?!.:;,।")


def compose(items: list, P: dict, lang: str, counter: list, proper: set = frozenset()) -> str:
    """Bullets -> flowing sentences. items: [(level, text)]"""
    top = []
    for lvl, raw in items:
        txt = normalise(raw, lang)
        if not txt or (_LINK.search(raw) and len(txt.split()) <= 2):   # "Visit https://..." -> nothing left to say
            continue
        if lvl <= 0 or not top:
            top.append([txt, []])
        else:
            top[-1][1].append(txt)

    units, run = [], []     # units: (text, is_list_sentence)

    def flush():
        if not run:
            return
        if len(run) == 1:
            units.append((finish(cap(run[0]) if lang == "en" else run[0], P), False))
        else:
            intro = P["list_intro"][counter[0] % len(P["list_intro"])]
            counter[0] += 1
            units.append((intro.format(items=join_list(run, P)), True))
        run.clear()

    for txt, kids in top:
        if is_phrase(txt) and not kids:
            run.append(txt)
            continue
        flush()
        base = cap(txt) if lang == "en" else txt
        if kids:
            kid_txt = [(_lower_first(k, proper) if lang == "en" else k) for k in kids]
            sentence = finish(f"{base.rstrip('.;,:।')}, {P['including'].format(items=join_list(kid_txt, P))}", P)
        else:
            sentence = finish(base, P)
        units.append((sentence, False))
    flush()

    plain = [i for i, (_, is_list) in enumerate(units) if not is_list]
    if len(units) >= 3 and len(plain) >= 3:           # sequence words only for longer point lists
        for n, i in enumerate(plain):
            word = P["ordinals"][0] if n == 0 else (P["ordinals"][-1] if n == len(plain) - 1
                                                    else P["ordinals"][1 + (n - 1) % (len(P["ordinals"]) - 2)])
            s = _lower_first(units[i][0], proper) if lang == "en" else units[i][0]
            units[i] = (f"{word} {s}", False)
    return " ".join(u for u, _ in units)


# --------------------------------------------------------------------------- built-in writer
def builtin_script(deck: dict, lang: str) -> list:
    """Write one narration string per page."""
    P = PACKS.get(lang) or PACKS["en"]
    plang = lang if lang in PACKS else "en"
    pages, n = deck["pages"], len(deck["pages"])
    slides = deck["kind"] == "slides"
    deck_title = _title_text(normalise(deck.get("title") or "", plang))
    counter, tcount = [0], [0]
    proper = proper_nouns(deck)
    out = []

    for i, pg in enumerate(pages):
        title = _title_text(normalise(pg.get("title") or "", plang))
        notes = clean(pg.get("notes") or "")
        items = pg.get("items", [])
        parts = []

        if not slides:                                  # document / text: read it cleanly
            if title and i == 0 and title == deck_title:
                parts.append(finish(title, P))
            elif title:
                parts.append(finish(title, P))
            for lvl, txt in items:
                t = normalise(txt, plang)
                if t:
                    parts.append(finish(cap(t) if plang == "en" else t, P))
            out.append(" ".join(parts))
            continue

        is_closing = bool(title) and re.search(P["closing_re"], title, re.I) and len(items) <= 4 and i > 0
        if i == 0:
            parts.append(P["welcome"].format(title=title or deck_title or "this topic"))
            body = notes or compose(items, P, plang, counter, proper)
        elif is_closing:
            parts.append(P["closing"])
            body = ""
        else:
            if title:
                if i == 1:
                    parts.append(P["first"].format(title=title))
                elif i == n - 1 and n > 3:
                    parts.append(P["last"].format(title=title))
                else:
                    parts.append(P["trans"][tcount[0] % len(P["trans"])].format(title=title))
                    tcount[0] += 1
            body = notes or (explain(title, items) if plang == "en" and structured(title, items) else compose(items, P, plang, counter, proper))
        if body:
            parts.append(body)
        if i == n - 1 and not is_closing and n > 1:
            parts.append(P["closing"])
        out.append(" ".join(p for p in parts if p).strip())
    return out


def verbatim_script(deck: dict) -> list:
    out = []
    for pg in deck["pages"]:
        if pg.get("notes", "").strip():
            out.append(clean(pg["notes"]))
        else:
            lines = ([pg["title"]] if pg.get("title") else []) + [t for _, t in pg.get("items", [])]
            out.append(clean("\n".join(lines)))
    return out


# --------------------------------------------------------------------------- local AI writer (optional)
SYSTEM = ("You are a skilled presenter writing the spoken narration for a video. Rewrite the slide content as natural, "
          "engaging speech. Rules: do not add facts or numbers that are not on the slide; expand abbreviations; "
          "no bullet points, no markdown, no emojis, no stage directions, no slide numbers; cover every point, "
          "explaining what it means instead of just listing it; ignore obvious scanning errors and page headers; "
          "connect smoothly with the previous slide; output ONLY the narration text.")


def _ai_slide(model, deck, i, lang_name, pg, prev_text="", instructions="", related=()):
    pages, n = deck["pages"], len(deck["pages"])
    prev = pages[i - 1].get("title") if i else None
    bullets = "\n".join(("  " * max(l, 0)) + "- " + t for l, t in pg.get("items", []))
    role = ("This is the FIRST slide: start with a short welcome and introduce the topic." if i == 0 else
            "This is the LAST slide: wrap up and thank the audience." if i == n - 1 else "")
    outline = " | ".join((p.get("title") or f"slide {k + 1}") for k, p in enumerate(pages))[:600]
    size = sum(len(t) for _, t in pg.get("items", []))
    length = "2 to 4 sentences" if size < 300 else "4 to 8 sentences" if size < 900 else "8 to 14 sentences"
    tail = f"What you just said on the previous slide (do not repeat it): ...{prev_text[-250:]}\n" if prev_text else ""
    prompt = (f"Language: write in {lang_name}.\nPresentation: {deck.get('title') or 'Untitled'}\n"
              f"Outline of the whole talk: {outline}\n{tail}"
              f"Slide {i + 1} of {n}. Previous slide: {prev or 'none'}\n{role}\n"
              f"Slide title: {pg.get('title') or '(none)'}\nSlide content:\n{bullets or '(no text)'}\n"
              + (f"Speaker notes (use as the main source):\n{pg['notes']}\n" if pg.get("notes", "").strip() else "")
              + ("Related passages from elsewhere in this document (use only to explain terms on this slide; "
                 "do not narrate them):\n" + "".join(f"- {r['text'][:500]}\n" for r in related) if related else "")
              + f"\nLength: about {length}.\nNarration:")
    system = SYSTEM
    if instructions:
        system += ("\n\nThe presenter's own instructions on HOW to narrate (tone, style, audience, length, wording). "
                   "Follow them, but the rules above about not inventing facts and outputting only the narration still apply:\n"
                   + instructions)
    text = llm.generate(system, prompt, model)
    text = re.sub(r"[*#`_>]+", "", text).strip().strip('"')
    return text if len(text) >= 15 else ""


def write_script(deck: dict, src_lang, style: str, on_slide=lambda: None, instructions: str = "",
                 minutes: float = 0):
    if minutes:
        instructions += f"\nThe whole video should last about {minutes:g} minutes: use about " \
                        f"{int(minutes * WPM / max(len(deck['pages']), 1))} words for this slide."
    scripts, lang, engine = _write(deck, src_lang, style, on_slide, instructions)
    return fit(scripts, minutes), lang, engine


def _write(deck: dict, src_lang, style: str, on_slide, instructions: str):
    """Returns (scripts, script_lang, engine_label).
    script_lang is the language the scripts are written in (None = mixed/unknown -> always translate)."""
    n = len(deck["pages"])
    if style == "verbatim":
        for _ in range(n):
            on_slide()
        return verbatim_script(deck), src_lang, "Original text (read as written)"

    fallback = builtin_script(deck, src_lang or "en")
    builtin_lang = src_lang if src_lang in PACKS else None
    model = llm.status() if style == "auto" else None      # documents benefit from AI too
    if not model:
        for _ in range(n):
            on_slide()
        label = "Built-in script writer"
        if instructions and style == "auto":
            label += " (custom instructions need an AI model - none connected)"
        return fallback, builtin_lang, label

    lang_name = LANGS[src_lang][0] if src_lang else "the same language as the slide"
    out, errors = [], []
    index = rag.Index(rag.chunk_deck(deck))
    for i, pg in enumerate(deck["pages"]):
        try:
            text = _ai_slide(model, deck, i, lang_name, pg, out[-1] if out else "", instructions,
                             index.search(" ".join([pg.get("title", "")] + [t for _, t in pg.get("items", [])]),
                                          3, skip_page=i + 1))
        except Exception as e:
            errors.append(str(e))
            text = ""
        out.append(text or fallback[i])
        on_slide()
    label = f"AI ({model}) · RAG: {index.mode} search"
    if errors:
        label += f" · AI failed on {len(errors)} of {n} page(s), built-in writer used there: {errors[0][:150]}"
    # if the AI failed everywhere, the text is the built-in writer's, so report that language
    return out, (builtin_lang if len(errors) == n else src_lang), label
