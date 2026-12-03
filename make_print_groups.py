"""Build docs/d/prints_v1.txt: which printings are the same card.

Limitless lists, on every card page, the international prints with the same
card text ("Int. Prints"). Its Image Generator ("Use default art") shows each
such group as one print Limitless picks, with the counts added up; the
share page does the same with this table.

One line per group: the print to show first, then the others, "SET NUM"
separated by "|". Only groups with more than one print are written.

    python make_print_groups.py [--cache DIR]

Reads the card pages for every card in docs/d/cards_v1.txt (one page per
group), slowly, then asks the Image Generator which print it shows for each
group. Pages are cached in DIR so a rerun only asks for what's new. Not
shipped with the app.
"""
import argparse
import html
import os
import re
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
TABLE = os.path.join(ROOT, "docs", "d", "cards_v1.txt")
OUT = os.path.join(ROOT, "docs", "d", "prints_v1.txt")
BASE = "https://limitlesstcg.com/cards/"
DELAY_S = 0.8
SINCE = "2023-03-30"          # every card in a set from here on (Scarlet & Violet Energy)
PROMOS = ("SVP", "MEP")
LIST_MAX_AGE_S = 12 * 3600        # set lists: read again every run (new sets, new promos)
CARD_MAX_AGE_S = 60 * 86400       # card pages: now and then, for reprints of older cards
MONTHS = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}

LINE = re.compile(r"^(.+) ([A-Z0-9-]{2,7}) ([A-Z]*\d+[a-z]?)$")
ROW = re.compile(r"<tr[^>]*>\s*<td>\s*<a\s*(?:href=\"/cards/([^\"/]+)/([^\"/]+)\")?\s*>", re.S)


def game_key(code, number):
    """Limitless's LOR/TG24 is the game's 'LOR-TG 24' (Trainer / Galarian Gallery)."""
    m = re.match(r"^(TG|GG)(\d+)$", number)
    return f"{code}-{m.group(1)} {m.group(2)}" if m else f"{code} {number}"


def site_path(key):
    code, number = key.split(" ")
    m = re.match(r"^(\w+)-(TG|GG)$", code)
    return (m.group(1), m.group(2) + number) if m else (code, number)


def fetch_url(url, path, max_age=CARD_MAX_AGE_S):
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age:
        with open(path, encoding="utf-8") as f:
            return f.read()
    time.sleep(DELAY_S)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (print-groups build)"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            text = resp.read().decode("utf-8", "replace")
    except Exception as exc:
        print(f"  ! {url}: {exc}", file=sys.stderr)
        return ""
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return text


def card_name(page):
    m = re.search(r"<title>(.+?) - [^<]*?\(", page)
    return html.unescape(m.group(1)).strip() if m else None


def set_cards(cache):
    """'SET NUM' for every card in the sets out since SINCE, and the promos."""
    page = fetch_url(BASE, os.path.join(cache, "_sets.html"), LIST_MAX_AGE_S)
    codes = list(PROMOS)
    for code, date in re.findall(r'<td><a href="/cards/([A-Z0-9-]+)"><img.*?</a></td>\s*<td><a href="/cards/[^"]+">([^<]+)</a>', page, re.S):
        d, mon, yy = date.split()
        if f"20{yy}-{MONTHS[mon]:02d}-{int(d):02d}" >= SINCE:
            codes.append(code)
    out = []
    for code in codes:
        listing = fetch_url(BASE + code, os.path.join(cache, f"_set_{code}.html"), LIST_MAX_AGE_S)
        nums = sorted(set(re.findall(rf'href="/cards/{code}/([^"/?]+)"', listing)),
                      key=lambda n: (int(re.sub(r"\D", "", n) or 0), n))
        out += [game_key(code, n) for n in nums]
    return out


def fetch(code, number, cache):
    code, number = site_path(f"{code} {number}")
    return fetch_url(f"{BASE}{code}/{number}", os.path.join(cache, f"{code}_{number}.html"))


def prints_of(code, number, page):
    """The group's prints, oldest first, as 'SET NUM'."""
    start = page.find("card-prints-versions")
    if start < 0:
        return []
    end = page.find("</table>", start)
    out = []
    for m in ROW.finditer(page, start, end):
        out.append(game_key(m.group(1), m.group(2)) if m.group(1) else f"{code} {number}")
    return out


def limitless_defaults(lines, chunk=50):
    """Ask Limitless's Image Generator ("Use default art") which print it shows
    for each 'NAME SET NUM' line. Returns 'SET NUM' per line, or None."""
    import http.cookiejar
    import urllib.parse
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.addheaders = [("User-Agent", "Mozilla/5.0 (print-groups build)")]
    page = opener.open(BASE.replace("/cards/", "/tools/imggen"), timeout=30).read().decode("utf-8", "replace")
    m = re.search(r'name="_token"\s+value="([^"]*)"', page)
    token = m.group(1) if m else ""     # the form takes an empty one
    out = []
    for start in range(0, len(lines), chunk):
        part = lines[start:start + chunk]
        # distinct counts keep each answer tied to its line whatever the order
        body = "\n".join(f"{i + 1} {line}" for i, line in enumerate(part))
        data = urllib.parse.urlencode({"_token": token, "input": body, "standardize": "1"}).encode()
        time.sleep(DELAY_S)
        text = opener.open(BASE.replace("/cards/", "/tools/imggen"), data, timeout=60).read().decode("utf-8", "replace")
        m = re.search(r'name="data"\s+value="([^"]*)"', text)
        found = {}
        for item in html.unescape(m.group(1)).split() if m else ():
            count, _, card = item.partition(":")
            code, _, rest = card.partition("-")
            number = rest.split("~")[0]
            found[int(count)] = f"{code} {number}"
        out.extend(found.get(i + 1) for i in range(len(part)))
    return out


def pick_defaults(cache):
    """Put the print Limitless shows ("Use default art") first in every group."""
    names = {}
    with open(TABLE, encoding="utf-8") as f:
        for line in f:
            m = LINE.match(line.strip())
            if m and not line.startswith("#"):
                names[f"{m.group(2)} {m.group(3)}"] = m.group(1)
    with open(OUT, encoding="utf-8") as f:
        header = [l for l in f if l.startswith("#")]
    with open(OUT, encoding="utf-8") as f:
        groups = [l.strip().split("|") for l in f if l.strip() and not l.startswith("#")]
    asks, which = [], []
    for gi, group in enumerate(groups):
        plain = [p for p in group if "-" not in p.split(" ")[0]] or group
        known = next((p for p in plain if p in names), None)
        if not known:
            for p in plain:
                c, n = site_path(p)
                path = os.path.join(cache, f"{c}_{n}.html")
                if os.path.exists(path):
                    with open(path, encoding="utf-8") as f:
                        name = card_name(f.read())
                    if name:
                        names[p], known = name, p
                        break
        if known:
            asks.append(f"{names[known]} {known}")
            which.append(gi)
    answers = limitless_defaults(asks)
    changed = 0
    for gi, shown in zip(which, answers):
        group = groups[gi]
        if not shown or shown not in group:
            continue   # not this group's print: two lines merged into one, or none
        if group[0] != shown:
            changed += 1
        groups[gi] = [shown] + [p for p in group if p != shown]
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.writelines(header or ["# Printings with the same card text (from Limitless). Shown print first. make_print_groups.py\n"])
        for g in groups:
            f.write("|".join(g) + "\n")
    print(f"{len(answers)} groups asked, {sum(1 for a in answers if a)} answered, {changed} shown prints changed")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=os.path.join(ROOT, ".print_cache"))
    ap.add_argument("--defaults-only", action="store_true",
                    help="only re-pick each group's shown print from Limitless (keeps the groups)")
    args = ap.parse_args()
    os.makedirs(args.cache, exist_ok=True)
    if args.defaults_only:
        return pick_defaults(args.cache)

    cards = []
    with open(TABLE, encoding="utf-8") as f:
        for line in f:
            m = LINE.match(line.strip())
            if m and not line.startswith("#"):
                cards.append((m.group(2), m.group(3)))
    cards += [tuple(k.split(" ")) for k in set_cards(args.cache)]

    # Groups that share a print are one group: a new set's reprint lists the
    # older prints even while an older page (cached) doesn't list it yet.
    parent = {}

    def find(p):
        parent.setdefault(p, p)
        while parent[p] != p:
            parent[p] = parent[parent[p]]
            p = parent[p]
        return p

    seen = set()
    for i, (code, number) in enumerate(cards):
        key = f"{code} {number}"
        if key in seen:
            continue
        prints = prints_of(code, number, fetch(code, number, args.cache))
        if key not in prints:
            prints = [key] + prints
        seen.update(prints)
        root = find(prints[0])
        for p in prints[1:]:
            other = find(p)
            if other != root:
                parent[other] = root
        if i % 100 == 0:
            print(f"{i}/{len(cards)} cards", flush=True)
    members = {}
    for p in list(parent):
        members.setdefault(find(p), []).append(p)
    groups = [g for g in members.values() if len(g) > 1]   # pick_defaults() puts Limitless's print first

    # Limitless down or its pages changed: keep the table we have.
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            before = sum(1 for l in f if l.strip() and not l.startswith("#"))
        if len(groups) < before * 0.8:
            sys.exit(f"only {len(groups)} groups (the table has {before}) - not written")
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("# Printings with the same card text (from Limitless). Shown print first. make_print_groups.py\n")
        for g in groups:
            f.write("|".join(g) + "\n")
    print(f"wrote {len(groups)} groups to {OUT}")
    pick_defaults(args.cache)


if __name__ == "__main__":
    main()
