#!/usr/bin/env python3
"""Deterministic AI-writing-pattern scanner. Standard library only.

Usage:  python3 tools/slop_scan.py <file.md|file.txt|file.html> [--lexical] [--quiet]
  --lexical  only word/phrase/dash/opener gates; use on text extracted from a PDF,
             where headings and figure labels break the rhythm statistics.
Exit code 0 = all gates pass, 1 = at least one gate fails.

It flags patterns that make text read as machine-written. It does not judge
ideas. Use its output as a diagnosis, then rewrite the sentences yourself.
"""
import re, sys, statistics, html

BANNED_WORDS = """delve delves delving leverage leverages leveraging tapestry robust seamless seamlessly
pivotal testament landscape realm foster fosters fostering holistic synergy synergies navigate
navigating unlock unlocks unlocking unleash elevate elevates empower empowers empowering streamline
comprehensive multifaceted meticulous meticulously vibrant intricate crucial transformative nuanced
revolutionize revolutionise revolutionizing harness harnessing game-changer game-changing cutting-edge
ever-evolving groundbreaking paramount bustling plethora myriad embark embarking showcase showcasing
underscore underscores spearhead utilize utilise utilizing""".split()

BANNED_PHRASES = [
    "it's important to note", "it is important to note", "it's worth noting", "it is worth noting",
    "in today's", "rapidly evolving", "plays a crucial role", "plays a vital role", "a wide range of",
    "at its core", "in conclusion", "in summary", "the world of", "when it comes to", "whether you're",
    "dive into", "deep dive", "stands as", "serves as a", "not only", "more than just", "in an era",
    "the future of", "imagine a world", "let's explore", "here's the thing", "the reality is",
    "at the end of the day", "a testament to", "paving the way", "the power of",
]

OPENERS = ["furthermore", "moreover", "additionally", "in addition", "overall", "ultimately",
           "consequently", "notably", "importantly", "interestingly", "in essence", "thus"]

HEDGES = ["could potentially", "may potentially", "might potentially", "it is possible that",
          "to some extent", "arguably", "in many ways", "generally speaking"]


def load(path):
    """Returns (all_text, prose_text). prose_text drops headings, so rhythm stats see only prose."""
    raw = open(path, encoding="utf-8", errors="ignore").read()
    if path.lower().endswith((".html", ".htm")):
        raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
        raw = re.sub(r"(?is)<h\d[^>]*>(.*?)</h\d>", lambda m: "\n# " + re.sub(r"<[^>]+>", " ", m.group(1)) + "\n\n", raw)
        raw = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</div>|</td>|</tr>", "\n", raw)
        raw = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    raw = re.sub(r"(?s)```.*?```", " ", raw)          # fenced code blocks
    raw = re.sub(r"[*_`]{1,3}", "", raw)              # markdown emphasis
    prose = re.sub(r"(?m)^\s*#+.*$", "", raw)        # drop heading lines
    full = re.sub(r"(?m)^\s*#+\s*", "", raw)
    return full, prose


def sentences(text):
    flat = re.sub(r"\s+", " ", text)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", flat)
    return [p.strip() for p in parts if len(p.split()) >= 2]


def main():
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(2)
    text, prose = load(sys.argv[1])
    lexical = "--lexical" in sys.argv
    low = text.lower()
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'’\-]*", text)
    sents = sentences(prose)
    lens = [] if lexical else [len(s.split()) for s in sents]
    paras = [] if lexical else [p for p in re.split(r"\n\s*\n", prose) if len(p.split()) >= 8]
    fails, report = [], []

    def gate(name, ok, detail):
        report.append(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
        if not ok:
            fails.append(name)

    hits = [w for w in BANNED_WORDS if re.search(rf"\b{re.escape(w)}\b", low)]
    gate("banned words", not hits, ", ".join(hits) or "none")
    ph = [p for p in BANNED_PHRASES if p in low.replace("’", "'")]
    gate("banned phrases", not ph, ", ".join(ph) or "none")

    dashes = text.count("—") + len(re.findall(r"\s–\s", text)) + len(re.findall(r"\s--\s", text))
    gate("em/en dashes as punctuation", dashes == 0, f"{dashes} found")

    semis = text.count(";")
    gate("semicolons", semis == 0, f"{semis} found")
    dots = text.count("\u00b7")
    gate("middle-dot separators", dots == 0, f"{dots} found")

    pairs = re.findall(r"\b(?:is|are|was|were)\s+(?:\w+\s+){0,2}\w+\.\s+[A-Z][^.]{0,60}?\b(?:is|are|was|were)(?:\s+not|n't)\b", text)
    notxy = re.findall(r"(?i)\b(?:isn't|is not|wasn't|not)\s+(?:just\s+|only\s+|merely\s+|about\s+)?[^.;:]{1,60}?[,;]\s*(?:but|it's|it is)\b", text)
    gate('antithesis: "not X, but Y" plus "X is fine. Y is not." (max 1 in total)', len(notxy) + len(pairs) <= 1, f"{len(notxy)} + {len(pairs)} found")

    opener_hits = [s.split()[0].strip(",").lower() for s in sents
                   if s.split()[0].strip(",").lower() in OPENERS]
    gate("formal transition openers", not opener_hits, ", ".join(opener_hits) or "none")

    triplets = re.findall(r"\b\w+(?:\s\w+){0,2},\s\w+(?:\s\w+){0,2},?\s(?:and|or)\s\w+", prose)
    per100 = 100 * len(triplets) / max(len(words), 1)
    if not lexical:
        gate("list-of-three density (<=0.6 per 100 words)", per100 <= 0.6, f"{len(triplets)} found ({per100:.2f}/100w)")

    rq = 0 if not lexical else None
    if not lexical:
        for a, b in zip(sents, sents[1:]):
            if a.endswith("?") and re.match(r"(?i)(because|the answer|simple|it's simple|that's where|here's why|enter)\b", b):
                rq += 1
        gate("rhetorical question + self-answer", rq == 0, f"{rq} found")

    hedge_hits = [h for h in HEDGES if h in low]
    gate("stacked hedges", not hedge_hits, ", ".join(hedge_hits) or "none")

    if len(lens) >= 8:
        cv = statistics.pstdev(lens) / statistics.mean(lens)
        mid = sum(1 for n in lens if 12 <= n <= 22) / len(lens)
        short = sum(1 for n in lens if n <= 7)
        long_ = sum(1 for n in lens if n >= 30)
        gate("sentence-length variation (CV >= 0.45)", cv >= 0.45, f"CV={cv:.2f}, mean={statistics.mean(lens):.1f}")
        gate("metronome share of 12-22 word sentences (<= 55%)", mid <= 0.55, f"{mid:.0%}")
        gate("has short punchy sentences (>=3 of <=7 words)", short >= 3, f"{short}")
        gate("has long reasoning sentences (>=2 of >=30 words)", long_ >= 2, f"{long_}")
    if len(paras) >= 4:
        pl = [len(p.split()) for p in paras]
        pcv = statistics.pstdev(pl) / statistics.mean(pl)
        gate("paragraph-length variation (CV >= 0.35)", pcv >= 0.35, f"CV={pcv:.2f}")

    endings = [] if lexical else [p.strip().split(".")[-2].strip() if p.strip().count(".") >= 2 else "" for p in paras]
    moral = sum(1 for e in endings if 0 < len(e.split()) <= 8)
    if not lexical:
        report.append(f"[INFO] paragraphs ending in a short one-liner: {moral}/{len(paras)} (if most do, it reads formulaic)")
    else:
        report.append("[INFO] lexical mode: rhythm, triplet and rhetorical-question gates skipped")
    report.append(f"[INFO] words={len(words)} sentences={len(sents)} paragraphs={len(paras)}")

    if "--quiet" not in sys.argv:
        print("\n".join(report))
        if len(lens) >= 8:
            longest = sorted(sents, key=lambda s: -len(s.split()))[:2]
            print("[INFO] longest sentences:", *[f"  ({len(s.split())}w) {s[:140]}" for s in longest], sep="\n")
    print(f"\nRESULT: {'PASS' if not fails else 'FAIL'} ({len(fails)} failing gate(s){': ' + '; '.join(fails) if fails else ''})")
    sys.exit(0 if not fails else 1)


if __name__ == "__main__":
    main()
