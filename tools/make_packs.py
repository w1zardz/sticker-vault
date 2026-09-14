#!/usr/bin/env python3
"""Заливает уникальные стикеры в стикерпаки через Bot API и пишет docs/packs.json.

usage: BOT_TOKEN=... OWNER_ID=<telegram user id> tools/make_packs.py [--only ids.txt] [--title "Наши стикеры"] [--slug nashi]
Владелец (OWNER_ID) должен хоть раз написать боту /start.
"""
import argparse, json, os, sys, time, urllib.request, uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACK_SIZE = 120
FORMAT = {"webp": "static", "tgs": "animated", "webm": "video"}


def call(method, fields=None, files=None):
    url = f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/{method}"
    boundary = uuid.uuid4().hex
    body = b""
    for k, v in (fields or {}).items():
        body += f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    for k, path in (files or {}).items():
        body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{os.path.basename(path)}"\r\n'
                 f"Content-Type: application/octet-stream\r\n\r\n").encode() + open(path, "rb").read() + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(url, body, {"Content-Type": f"multipart/form-data; boundary={boundary}"})
    while True:
        try:
            res = json.load(urllib.request.urlopen(req, timeout=120))
        except urllib.error.HTTPError as e:
            res = json.load(e)
        if res.get("ok"):
            return res["result"]
        retry = res.get("parameters", {}).get("retry_after")
        if retry:
            print(f"  flood wait {retry}s", flush=True)
            time.sleep(retry + 1)
            continue
        raise RuntimeError(f"{method}: {res.get('description')}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="файл со списком id (по одному в строке или через запятую)")
    ap.add_argument("--title", default="Наши стикеры")
    ap.add_argument("--slug", default="nashi")
    a = ap.parse_args()

    owner = int(os.environ["OWNER_ID"])
    bot = call("getMe")["username"]
    data = json.load(open(os.path.join(ROOT, "docs", "data.json")))
    stickers = [s for s in data["stickers"] if s["kind"] in FORMAT]
    if a.only:
        wanted = [x.strip() for x in open(a.only).read().replace(",", "\n").split() if x.strip()]
        by_id = {s["id"]: s for s in stickers}
        stickers = [by_id[i] for i in wanted if i in by_id]

    packs_path = os.path.join(ROOT, "docs", "packs.json")
    packs = json.load(open(packs_path)) if os.path.exists(packs_path) else {}

    chunks = [stickers[i:i + PACK_SIZE] for i in range(0, len(stickers), PACK_SIZE)]
    for n, chunk in enumerate(chunks, 1):
        name = f"{a.slug}{n if len(chunks) > 1 else ''}_by_{bot}"
        title = f"{a.title} {n}" if len(chunks) > 1 else a.title
        done = set(packs.get(name, []))
        todo = [s for s in chunk if s["id"] not in done]
        print(f"{name}: {len(done)} уже есть, заливаю {len(todo)}", flush=True)
        for s in todo:
            path = os.path.join(ROOT, "src", f'{s["id"]}.{s["kind"]}')
            sticker = {"sticker": "attach://f", "format": FORMAT[s["kind"]], "emoji_list": ["🙂"]}
            try:
                if not done:
                    call("createNewStickerSet", {"user_id": owner, "name": name, "title": title,
                                                 "stickers": json.dumps([sticker])}, {"f": path})
                else:
                    call("addStickerToSet", {"user_id": owner, "name": name, "sticker": json.dumps(sticker)}, {"f": path})
            except RuntimeError as e:
                print(f"  пропуск {s['id']} ({s['kind']}): {e}", flush=True)
                continue
            done.add(s["id"])
            packs[name] = [x["id"] for x in chunk if x["id"] in done]
            json.dump(packs, open(packs_path, "w"), ensure_ascii=False, indent=1)
        print(f"  https://t.me/addstickers/{name}", flush=True)


if __name__ == "__main__":
    main()
