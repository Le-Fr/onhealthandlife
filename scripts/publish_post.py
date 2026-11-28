#!/usr/bin/env python3
"""Turn one post from the Writing Desk app into Jekyll files in this repo.

Usage:
  publish_post.py write  POST_JSON PHOTO_DIR   -> writes _posts/... and images/<slug>/..., prints {"slug","date","url"}
  publish_post.py remove POST_JSON             -> deletes that post's files, prints {"removed": slug}

POST_JSON is the post document as stored by the app (title, body, photos[{id, caption}],
and optionally slug/liveDate from an earlier publish). PHOTO_DIR holds each photo saved
as <asset id>.<ext> (any image extension).
"""
import datetime as dt
import glob
import html
import json
import os
import re
import shutil
import sys
import unicodedata

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://onhealthandlife.com"
TZ = dt.timezone(dt.timedelta(hours=-6))  # America/Chicago (standard time is fine for dates)


def slugify(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return (text[:60].rstrip("-")) or "post"


def unique_slug(base, date):
    slug, n = base, 2
    while glob.glob(os.path.join(REPO, "_posts", f"*-{slug}.md")) or os.path.isdir(os.path.join(REPO, "images", slug)):
        slug = f"{base}-{n}"
        n += 1
    return slug


def find_photo(photo_dir, asset_id):
    for path in glob.glob(os.path.join(photo_dir, asset_id + "*")):
        if os.path.isfile(path):
            return path
    return None


def figure(src, caption):
    cap = html.escape(caption or "")
    alt = cap or "Photo"
    out = f'<figure><img src="{src}" alt="{alt}" loading="lazy">'
    if cap:
        out += f"<figcaption>{cap}</figcaption>"
    return out + "</figure>"


URL_RE = re.compile(r'(?<![("<\[])\bhttps?://[^\s<>()\[\]]+[^\s<>()\[\].,;:!?\'"]')


def render_para(text):
    """Escape her text for HTML, turning bare web addresses into links."""
    out, last = [], 0
    for m in URL_RE.finditer(text):
        out.append(html.escape(text[last:m.start()], quote=False))
        url = m.group(0)
        out.append(f'<a href="{html.escape(url)}" target="_blank" rel="noopener">{html.escape(url, quote=False)}</a>')
        last = m.end()
    out.append(html.escape(text[last:], quote=False))
    return "".join(out)


def clean_sources(items):
    out = []
    for s in items or []:
        url = (s.get("url") or "").strip()
        if not re.match(r"^https?://", url):
            if re.match(r"^[\w-]+(\.[\w-]+)+(/|$)", url):
                url = "https://" + url
            else:
                continue
        label = (s.get("label") or "").strip() or re.sub(r"^https?://(www\.)?", "", url).split("/")[0]
        out.append({"label": label[:120], "url": url})
    return out


def gallery_item(src, caption):
    cap = html.escape(caption or "")
    out = f'<figure><a href="{src}"><img src="{src}" alt="{cap or "Photo"}" loading="lazy"></a>'
    if cap:
        out += f"<figcaption>{cap}</figcaption>"
    return out + "</figure>"


def existing_files(slug):
    return glob.glob(os.path.join(REPO, "_posts", f"*-{slug}.md"))


def write(post, photo_dir):
    title = (post.get("title") or "").strip() or "Untitled post"
    body = (post.get("body") or "").replace("\r\n", "\n").strip()
    slug = post.get("slug")
    date = post.get("liveDate")
    stamp = post.get("liveStamp")
    if not slug or not date:
        now = dt.datetime.now(TZ)
        date = now.strftime("%Y-%m-%d")
        stamp = now.strftime("%H:%M:%S")
        slug = unique_slug(slugify(title), date)
    # clear an earlier version of this post
    for f in existing_files(slug):
        os.remove(f)
    img_dir = os.path.join(REPO, "images", slug)
    shutil.rmtree(img_dir, ignore_errors=True)
    os.makedirs(img_dir, exist_ok=True)

    srcs = []
    for i, ph in enumerate(post.get("photos") or [], start=1):
        path = find_photo(photo_dir, ph["id"])
        if not path:
            raise SystemExit(f"missing photo {ph['id']}")
        ext = os.path.splitext(path)[1].lower() or ".jpg"
        name = f"{i}{ext}"
        shutil.copyfile(path, os.path.join(img_dir, name))
        srcs.append((f"/images/{slug}/{name}", ph.get("caption") or ""))

    paras = [render_para(p.strip()) for p in re.split(r"\n\s*\n", body) if p.strip()]
    cover = srcs[0] if srcs else None
    rest = srcs[1:]
    # spread the remaining photos evenly between paragraphs
    blocks = []
    slots = {}
    if post.get("kind") == "gallery":
        blocks.extend(paras)
        if rest:
            blocks.append('<div class="gallery">' + "".join(gallery_item(*ph) for ph in rest) + "</div>")
        rest = []
    elif rest:
        n = max(len(paras), 1)
        for k, ph in enumerate(rest):
            after = round((k + 1) * n / (len(rest) + 1)) if paras else 0
            slots.setdefault(after, []).append(ph)
    blocks.extend(figure(*ph) for ph in slots.get(0, []))
    carry = []
    for i, p in enumerate(paras if post.get("kind") != "gallery" else [], start=1):
        blocks.append(p)
        carry += slots.get(i, [])
        if carry and not re.match(r"#{1,6}\s", p):
            blocks.extend(figure(*ph) for ph in carry)
            carry = []
    blocks.extend(figure(*ph) for ph in carry)

    lines = []
    for ln in body.split("\n"):
        ln = re.sub(r"^\s*(#{1,6}\s+|[-*+]\s+|\d+[.)]\s+|>\s*)", "", ln).strip()
        if ln and not re.search(r"[.!?:;,…]$", ln):
            ln += "."
        lines.append(ln)
    plain = " ".join(lines)
    plain = re.sub(r"\*\*|__|https?://\S+", "", plain)
    plain = re.sub(r"\s+", " ", plain).strip()
    summary = plain[:180].rsplit(" ", 1)[0] + "…" if len(plain) > 180 else plain
    fm = ["---", "layout: post", f"title: {json.dumps(title)}", f"date: {date} {stamp or '08:00:00'} -0600"]
    if cover:
        fm += [f"cover: {cover[0]}", f"cover_caption: {json.dumps(cover[1])}", f"thumb: {cover[0]}", f"image: {cover[0]}"]
    if summary:
        fm.append(f"summary: {json.dumps(summary)}")
        fm.append(f"description: {json.dumps(summary)}")
    if post.get("kind") == "gallery":
        fm.append("gallery: true")
    topic = post.get("topic")
    if topic in ("health", "kitchen", "family"):
        fm.append(f"topic: {topic}")
    terms = [t.strip() for t in (post.get("indexTerms") or []) if isinstance(t, str) and t.strip()]
    if terms:
        fm.append("index_terms: " + json.dumps(terms[:20]))
    sources = clean_sources(post.get("sources"))
    if sources:
        fm.append("sources:")
        for src in sources:
            fm.append(f"  - label: {json.dumps(src['label'])}")
            fm.append(f"    url: {json.dumps(src['url'])}")
    fm.append("---")
    path = os.path.join(REPO, "_posts", f"{date}-{slug}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(fm) + "\n\n" + "\n\n".join(blocks) + "\n")
    y, m, d = date.split("-")
    print(json.dumps({"slug": slug, "date": date, "stamp": stamp, "url": f"{SITE}/{y}/{m}/{d}/{slug}/"}))


def remove(post):
    slug = post.get("slug")
    if slug:
        for f in existing_files(slug):
            os.remove(f)
        shutil.rmtree(os.path.join(REPO, "images", slug), ignore_errors=True)
    print(json.dumps({"removed": slug}))


if __name__ == "__main__":
    mode = sys.argv[1]
    with open(sys.argv[2], encoding="utf-8") as f:
        doc = json.load(f)
    doc = doc.get("data", doc) if isinstance(doc.get("data"), dict) else doc
    if mode == "write":
        write(doc, sys.argv[3])
    elif mode == "remove":
        remove(doc)
    else:
        raise SystemExit("mode must be write or remove")
