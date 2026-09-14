// Sticker vault bot: long polling, inline mode with cached stickers, Mini App menu button.
// env: BOT_TOKEN, OWNER_ID, WEBAPP_URL
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const DIR = path.dirname(fileURLToPath(import.meta.url));
for (const line of fs.existsSync(path.join(DIR, ".env")) ? fs.readFileSync(path.join(DIR, ".env"), "utf8").split("\n") : []) {
  const m = line.match(/^\s*([A-Z_]+)\s*=\s*(.*)\s*$/);
  if (m && !process.env[m[1]]) process.env[m[1]] = m[2];
}
const { BOT_TOKEN, OWNER_ID, WEBAPP_URL } = process.env;
if (!BOT_TOKEN || !OWNER_ID || !WEBAPP_URL) throw new Error("BOT_TOKEN, OWNER_ID, WEBAPP_URL required");

const API = `https://api.telegram.org/bot${BOT_TOKEN}`;
const DATA = JSON.parse(fs.readFileSync(path.join(DIR, "data.json"), "utf8"));
const IDS_FILE = path.join(DIR, "file_ids.json");
const fileIds = fs.existsSync(IDS_FILE) ? JSON.parse(fs.readFileSync(IDS_FILE, "utf8")) : {};
const EXT = { webp: "webp", tgs: "tgs", webm: "webm" };
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function call(method, params = {}, file) {
  for (;;) {
    let body;
    if (file) {
      body = new FormData();
      for (const [k, v] of Object.entries(params)) body.append(k, typeof v === "object" ? JSON.stringify(v) : String(v));
      body.append(file.field, new Blob([fs.readFileSync(file.path)]), path.basename(file.path));
    }
    const res = await fetch(`${API}/${method}`, file ? { method: "POST", body } : {
      method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(params),
    }).then(r => r.json()).catch(e => ({ ok: false, description: String(e) }));
    if (res.ok) return res.result;
    if (res.parameters?.retry_after) { await sleep((res.parameters.retry_after + 1) * 1000); continue; }
    throw new Error(`${method}: ${res.description}`);
  }
}

let uploading = false;
async function uploadMissing(chatId) {
  if (uploading) return;
  uploading = true;
  const todo = DATA.stickers.filter(s => !fileIds[s.id] && EXT[s.kind]);
  let ok = 0, fail = 0;
  const status = await call("sendMessage", { chat_id: chatId, text: `Загружаю ${todo.length} стикеров в Telegram…` });
  for (const s of todo) {
    try {
      const msg = await call("sendSticker", { chat_id: chatId, disable_notification: true },
        { field: "sticker", path: path.join(DIR, "src", `${s.id}.${EXT[s.kind]}`) });
      fileIds[s.id] = msg.sticker?.file_id || msg.document?.file_id;
      fs.writeFileSync(IDS_FILE, JSON.stringify(fileIds));
      await call("deleteMessage", { chat_id: chatId, message_id: msg.message_id }).catch(() => {});
      ok++;
    } catch (e) {
      console.error("upload", s.id, s.kind, e.message);
      fail++;
    }
    if ((ok + fail) % 25 === 0) await call("editMessageText",
      { chat_id: chatId, message_id: status.message_id, text: `Загружаю… ${ok + fail}/${todo.length}` }).catch(() => {});
    await sleep(350);
  }
  await call("editMessageText", { chat_id: chatId, message_id: status.message_id,
    text: `Готово: ${Object.keys(fileIds).length} стикеров доступно${fail ? `, не удалось ${fail}` : ""}.` }).catch(() => {});
  uploading = false;
}

const ready = () => DATA.stickers.filter(s => fileIds[s.id]);

async function onInline(q) {
  console.log(`inline from ${q.from.id} q="${q.query}" offset=${q.offset}`);
  const list = ready();
  const query = q.query.trim().toLowerCase();
  const offset = Number(q.offset) || 0;
  let ordered = list;
  const pick = list.find(s => s.id === query);
  if (pick) ordered = [pick, ...list.filter(s => s !== pick)];
  const page = ordered.slice(offset, offset + 50);
  await call("answerInlineQuery", {
    inline_query_id: q.id,
    cache_time: 300,
    is_personal: false,
    next_offset: offset + 50 < ordered.length ? String(offset + 50) : "",
    results: page.map(s => ({ type: "sticker", id: s.id, sticker_file_id: fileIds[s.id] })),
    button: offset ? undefined : { text: "Открыть все стикеры", web_app: { url: WEBAPP_URL } },
  });
}

async function onMessage(m) {
  if (!m.text?.startsWith("/start")) return;
  const isOwner = String(m.from.id) === String(OWNER_ID);
  await call("sendMessage", {
    chat_id: m.chat.id,
    text: "Жми «Стикеры», выбирай стикер и чат — он улетит как настоящий стикер.\n\nИли в любом чате напиши @" + me.username,
    reply_markup: { inline_keyboard: [[{ text: "🧃 Стикеры", web_app: { url: WEBAPP_URL } }]] },
  });
  if (isOwner && ready().length < DATA.stickers.length) uploadMissing(m.chat.id).catch(e => { uploading = false; console.error(e); });
}

const me = await call("getMe");
await call("setChatMenuButton", { menu_button: { type: "web_app", text: "Стикеры", web_app: { url: WEBAPP_URL } } });
await call("setMyCommands", { commands: [{ command: "start", description: "Открыть стикеры" }] });
console.log(`@${me.username} up, inline=${me.supports_inline_queries}, ready=${ready().length}/${DATA.stickers.length}`);

let offset = 0;
for (;;) {
  try {
    const updates = await call("getUpdates", { offset, timeout: 50, allowed_updates: ["message", "inline_query"] });
    for (const u of updates) {
      offset = u.update_id + 1;
      const job = u.inline_query ? onInline(u.inline_query) : u.message ? onMessage(u.message) : null;
      job?.catch(e => console.error("update", e.message));
    }
  } catch (e) {
    console.error("poll", e.message);
    await sleep(3000);
  }
}
