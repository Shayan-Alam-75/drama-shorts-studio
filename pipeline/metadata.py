"""Generate Shorts title, description and tags in the @kgf1edit style."""
from __future__ import annotations

import re

DEFAULT_HASHTAGS = ["#foryou", "#viralvideo", "#pakistanidrama", "#viralshorts", "#shorts"]
DEFAULT_MASCOT_HASHTAGS = ["#islamicreminder", "#sunnah", "#halal", "#dailyreminder", "#foryou", "#shorts"]
DEFAULT_EMOJIS = ["🤠🔥", "🤠🤣", "😡🔥", "❤🤠", "🥰🤣"]
MASCOT_EMOJIS = ["🤲✨", "🌼✨", "😊✨", "🌱✨"]


def _clean(text):
    text = (text or "").strip()
    text = re.sub(r"\|?\s*kgf\s*1?\s*edits?\s*\|?", "", text, flags=re.I)
    text = re.sub(r"#\S+", "", text)
    text = re.sub(r"\s+", " ", text).strip(" -|.")
    return text


def _fit_title(caption, emoji, brand, hashtags, limit=100):
    brand_part = f"| {brand.upper()} |"
    cap = caption
    while True:
        base = f"{cap} {emoji}".strip()
        hashtag_part = ""
        for h in hashtags:
            candidate = f"{base} {brand_part} {hashtag_part} {h}".replace("  ", " ").strip()
            if len(candidate) <= limit:
                hashtag_part = (hashtag_part + " " + h).strip()
        title = f"{base} {brand_part} {hashtag_part}".replace("  ", " ").strip()
        if len(title) <= limit:
            return title
        if len(cap) <= 8:
            return title[:limit].rstrip()
        cap = cap[:-1].rstrip()


def build_metadata(item, brand="Drama Pulse"):
    is_mascot = (item.get("source_type") == "mascot") or (item.get("niche") == "halal-reminders")
    default_tags = DEFAULT_MASCOT_HASHTAGS if is_mascot else DEFAULT_HASHTAGS
    caption = _clean(item.get("caption") or item.get("title") or "")
    drama = (item.get("drama") or "").strip()
    niche_group = item.get("series") or "Sunnah Reminder"
    if not caption:
        caption = (f"{niche_group}" if is_mascot else
                   (f"{drama} Best Scene" if drama else "Pakistani Drama Best Scene"))
    if len(caption) > 70:
        caption = caption[:70].rstrip(" ,.-")

    tags_raw = item.get("tags") or []
    if isinstance(tags_raw, str):
        tags_raw = [t.strip() for t in re.split(r"[,;]", tags_raw) if t.strip()]
    raw_hashtags = item.get("hashtags") or []
    if isinstance(raw_hashtags, str):
        raw_hashtags = re.findall(r"#\w+", raw_hashtags)
    hashtags = []
    for h in list(raw_hashtags) + list(default_tags):
        h = str(h).strip()
        if not h:
            continue
        if not h.startswith("#"):
            h = "#" + re.sub(r"[^\w]", "", h)
        if len(h) > 2 and h.lower() not in [x.lower() for x in hashtags]:
            hashtags.append(h)
    hashtags = hashtags[:6]

    if is_mascot:
        emoji = item.get("emoji") or MASCOT_EMOJIS[sum(ord(c) for c in caption) % len(MASCOT_EMOJIS)]
    else:
        emoji = item.get("emoji") or DEFAULT_EMOJIS[sum(ord(c) for c in caption) % len(DEFAULT_EMOJIS)]
    title = _fit_title(caption, emoji, brand, hashtags)

    desc_hashtags = []
    for h in hashtags + default_tags:
        if h.lower() not in [x.lower() for x in desc_hashtags]:
            desc_hashtags.append(h)
    if is_mascot:
        credit = item.get("credit") or "Original animation and voiceover. Hadith references are cited on screen."
        desc_lines = [
            title,
            "",
            f"One sunnah a day with Mithu. Halal, no music, original animation from {brand}.",
            "",
            " ".join(desc_hashtags[:10]),
            "",
            f"Source: {credit}",
            "",
            "Follow for a new reminder every day.",
        ]
        description = "\n".join(desc_lines)[:4900]
        default_tag_list = [
            "islamic reminder", "sunnah", "daily sunnah", "halal", "daily reminder",
            "islamic shorts", "muslim reminder", "quran", "hadith", "foryou", brand,
        ]
    else:
        credit = item.get("credit") or "Original drama scene; all rights belong to the respective drama channel and producers."
        desc_lines = [
            title,
            "",
            f"{drama + ' ' if drama else ''}best scene in Roman Urdu. Daily drama shorts from {brand}.",
            "",
            " ".join(desc_hashtags),
            "",
            f"Credit: {credit}",
        ]
        description = "\n".join(desc_lines)[:4900]
        default_tag_list = [
            "pakistani drama", drama, "drama shorts", "pakistani drama shorts", "best scene",
            "viral shorts", "foryou", brand,
        ]

    tag_list = []
    for t in [
        *default_tag_list, *tags_raw,
    ]:
        t = re.sub(r"[^\w\s'-]", "", str(t)).strip()
        if t and t.lower() not in [x.lower() for x in tag_list]:
            tag_list.append(t)
    # YouTube tags field max 500 chars including commas.
    kept, total = [], 0
    for t in tag_list:
        add = len(t) + (1 if kept else 0)
        if total + add > 480:
            continue
        kept.append(t)
        total += add
    return {
        "title": title,
        "description": description,
        "tags": kept,
        "hashtags": desc_hashtags,
        "caption": caption,
        "drama": (niche_group if is_mascot else (drama or "Pakistani Drama")),
    }
