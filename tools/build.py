#!/usr/bin/env python3
"""Собирает уникальные стикеры из HTML-экспорта Telegram Desktop в сайт docs/.

usage: tools/build.py "<путь к ChatExport_...>"
"""
import gzip, hashlib, itertools, json, os, re, shutil, subprocess, sys, tempfile
import numpy as np
from PIL import Image, ImageSequence
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "docs")
SRC = os.path.join(ROOT, "src")          # оригиналы для бота (в сайт не попадают)
MONTHS = {m: i + 1 for i, m in enumerate(
    "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split())}


def iso(title):
    d, mon, y, t = re.match(r"(\d+) (\S+) (\d+), (\S+)", title).groups()
    return f"{y}-{MONTHS[mon]:02d}-{int(d):02d}T{t}"


def page_key(name):
    m = re.search(r"messages(\d*)\.html", name)
    return int(m.group(1) or 1)


def parse(export):
    pages = sorted((f for f in os.listdir(export) if re.fullmatch(r"messages\d*\.html", f)), key=page_key)
    sender, uses = None, []
    for p in pages:
        html = open(os.path.join(export, p), encoding="utf-8").read()
        for chunk in html.split('<div class="message default clearfix')[1:]:
            fm = re.search(r'<div class="from_name">\s*(.*?)\s*(?:<|$)', chunk)
            if fm and not chunk.startswith(" joined"):
                sender = re.sub(r"\s+via @\S+", "", fm.group(1)).strip()
            for href in re.findall(r'class="sticker_wrap[^"]*" href="stickers/([^"]+)"', chunk):
                dm = re.search(r'class="pull_right date details" title="([^"]+)"', chunk)
                uses.append((href, sender, iso(dm.group(1))))
    return uses


def kind(path):
    head = open(path, "rb").read(16)
    if head[:2] == b"\x1f\x8b":
        return "tgs"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    return "bin"


def webm_to_webp(src, dst):
    """VP9 с альфой -> анимированный webp (Safari не умеет прозрачный webm)."""
    fps = subprocess.run(["ffprobe", "-v", "0", "-select_streams", "v:0", "-show_entries",
                          "stream=r_frame_rate", "-of", "csv=p=0", src],
                         capture_output=True, text=True).stdout.strip() or "30/1"
    a, b = (fps.split("/") + ["1"])[:2]
    delay = max(20, round(1000 * float(b) / float(a)))
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["ffmpeg", "-v", "error", "-c:v", "libvpx-vp9", "-i", src,
                        "-vf", "scale=256:256:force_original_aspect_ratio=decrease",
                        "-pix_fmt", "rgba", os.path.join(tmp, "f%04d.png")], check=True)
        frames = sorted(os.path.join(tmp, f) for f in os.listdir(tmp))
        subprocess.run(["img2webp", "-loop", "0", "-lossy", "-q", "70", "-d", str(delay), *frames,
                        "-o", dst], check=True, capture_output=True)


SIMILAR = 0.89  # ниже начинаются разные стикеры с общим фоном (другая подпись/цвет)


def features(path):
    """До 8 кадров: обрезка по альфе, серый фон, 32x32, z-нормировка — устойчиво к пересжатию, фазе и кропу."""
    fr = [f.copy() for f in ImageSequence.Iterator(Image.open(path))]
    out = []
    for i in sorted({int(k * len(fr) / 8) for k in range(8)}):
        f = fr[i].convert("RGBA")
        bb = f.getchannel("A").point(lambda a: 255 if a > 20 else 0).getbbox()
        if bb:
            f = f.crop(bb)
        bg = Image.new("RGBA", f.size, (128, 128, 128, 255))
        bg.alpha_composite(f)
        v = np.asarray(bg.convert("L").resize((32, 32), Image.BILINEAR), dtype=np.float32).ravel()
        v = (v - v.mean()) / (v.std() + 8)
        out.append(v / (np.linalg.norm(v) or 1))
    return np.stack(out)


def merge_visual(items):
    """Склеивает визуальные дубли: один стикер, пришедший разными файлами."""
    parent = {g["id"]: g["id"] for g in items}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    feats = {g["id"]: features(os.path.join(SITE, g["src"])) for g in items if g["kind"] != "tgs"}
    for a, b in itertools.combinations(feats, 2):
        m = feats[a] @ feats[b].T
        if min(m.max(1).mean(), m.max(0).mean()) >= SIMILAR:
            parent[find(a)] = find(b)
    extra = os.path.join(ROOT, "tools", "merge_extra.json")
    for grp in json.load(open(extra)) if os.path.exists(extra) else []:
        for x in grp[1:]:
            if x in parent and grp[0] in parent:
                parent[find(x)] = find(grp[0])

    clusters = {}
    for g in items:
        clusters.setdefault(find(g["id"]), []).append(g)
    merged = []
    for grp in clusters.values():
        grp.sort(key=lambda g: -g["count"])
        head = grp[0]
        for g in grp[1:]:
            head["count"] += g["count"]
            for s, n in g["by"].items():
                head["by"][s] = head["by"].get(s, 0) + n
            head["first"], head["last"] = min(head["first"], g["first"]), max(head["last"], g["last"])
            for f in os.listdir(os.path.join(SITE, "s")):
                if f.startswith(g["id"]):
                    os.remove(os.path.join(SITE, "s", f))
            for f in os.listdir(SRC):
                if f.startswith(g["id"]):
                    os.remove(os.path.join(SRC, f))
        merged.append(head)
    print(f"visual merge: {len(items)} -> {len(merged)}")
    return merged


def is_dark(path):
    """Тёмный рисунок на прозрачном фоне — на тёмной плитке невидим."""
    fr = [f for f in ImageSequence.Iterator(Image.open(path))]
    px = np.asarray(fr[len(fr) // 2].convert("RGBA"), dtype=np.float32)
    vis = px[..., 3] > 20
    if vis.mean() > 0.9:
        return False
    return bool(vis.any() and px[..., :3][vis].mean() < 60)


def main():
    export = sys.argv[1]
    uses = parse(export)
    groups = {}
    for href, sender, when in uses:
        path = os.path.join(export, "stickers", href)
        if not os.path.isfile(path):
            continue
        h = hashlib.md5(open(path, "rb").read()).hexdigest()[:12]
        g = groups.setdefault(h, {"id": h, "path": path, "kind": kind(path), "count": 0,
                                  "by": {}, "first": when, "last": when})
        g["count"] += 1
        g["by"][sender] = g["by"].get(sender, 0) + 1
        g["first"], g["last"] = min(g["first"], when), max(g["last"], when)

    for d in (os.path.join(SITE, "s"), SRC):
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)

    def prep(g):
        ext = {"tgs": "tgs", "webp": "webp", "webm": "webm"}.get(g["kind"], "bin")
        shutil.copy(g["path"], os.path.join(SRC, f'{g["id"]}.{ext}'))
        if g["kind"] == "webp":
            shutil.copy(g["path"], os.path.join(SITE, "s", g["id"] + ".webp"))
            g["src"] = f's/{g["id"]}.webp'
        elif g["kind"] == "webm":
            webm_to_webp(g["path"], os.path.join(SITE, "s", g["id"] + ".webp"))
            g["src"] = f's/{g["id"]}.webp'
        elif g["kind"] == "tgs":
            with gzip.open(g["path"]) as f, open(os.path.join(SITE, "s", g["id"] + ".json"), "wb") as o:
                o.write(f.read())
            g["src"] = f's/{g["id"]}.json'
        return g

    with ThreadPoolExecutor(os.cpu_count()) as ex:
        items = list(ex.map(prep, groups.values()))
    items = merge_visual(items)

    items.sort(key=lambda g: (-g["count"], g["first"]))
    for g in items:
        g["dark"] = g["kind"] != "tgs" and is_dark(os.path.join(SITE, g["src"]))
    senders = {}
    for g in items:
        for s, n in g["by"].items():
            senders[s] = senders.get(s, 0) + n
    data = {
        "total": sum(g["count"] for g in items),
        "range": [min(g["first"] for g in items), max(g["last"] for g in items)],
        "senders": sorted(senders, key=senders.get, reverse=True),
        "stickers": [{k: g[k] for k in ("id", "kind", "src", "count", "by", "first", "last", "dark")} for g in items],
    }
    json.dump(data, open(os.path.join(SITE, "data.json"), "w"), ensure_ascii=False, separators=(",", ":"))
    print(f'uses={data["total"]} unique={len(items)} senders={senders} range={data["range"]}')


if __name__ == "__main__":
    main()
