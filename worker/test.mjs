// Швидка перевірка «прийомної» без Cloudflare: node worker/test.mjs
import w, { cleanThread, mainKb, platKb, perKb, askText, platFromAsk } from "./worker.js";
const assert = (c, m) => { if (!c) { console.error("FAIL", m); process.exit(1); } };
const calls = [];
globalThis.fetch = async (url, o) => { calls.push([String(url), JSON.parse(o.body)]); 
  return { status: 204, json: async () => ({ ok: true, result: { message_id: 99 } }) }; };
const kv = new Map();
const env = { BOT_TOKEN: "t", GH_TOKEN: "g", CHAT_ID: "-100", MENU: {
  put: async (k, v) => kv.set(k, v), get: async (k) => kv.get(k) ?? null, delete: async (k) => kv.delete(k),
  list: async ({ prefix }) => ({ keys: [...kv.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name })), list_complete: true }) } };
const ctx = { p: [], waitUntil(p) { this.p.push(p); } };
const hdr = async () => { const r = await w.fetch(new Request("https://x.dev/install"), env, ctx); return calls.pop()[1].secret_token; };
const sec = await hdr();
async function send(u, s = sec) {
  ctx.p = []; const r = await w.fetch(new Request("https://x.dev/tg", { method: "POST",
    headers: { "x-telegram-bot-api-secret-token": s }, body: JSON.stringify(u) }), env, ctx);
  await Promise.all(ctx.p); return r.status;
}
const from = { first_name: "Тетяна", last_name: "Андрєєва" };
const msg = { message_id: 7, chat: { id: -100 } };
assert(await send({}, "bad") === 403, "секрет");
calls.length = 0;
await send({ callback_query: { id: "1", data: "m:plat", from, message: msg } });
assert(calls.some(([u, b]) => u.endsWith("editMessageReplyMarkup") && b.reply_markup.inline_keyboard.length === 7), "список соцмереж");
assert(kv.has("open"), "меню відкрите");
calls.length = 0;
await send({ callback_query: { id: "2", data: "m:per:fb_white", from, message: msg } });
assert(JSON.stringify(calls).includes("rep:fb_white:30"), "періоди");
calls.length = 0;
await send({ callback_query: { id: "3", data: "rep:fb_white:7", from, message: msg } });
const gh = calls.find(([u]) => u.includes("api.github.com"));
const upd = JSON.parse(Buffer.from(gh[1].inputs.update, "base64").toString("utf8"));
assert(upd.callback_query.data === "rep:fb_white:7" && upd.callback_query.from.first_name === "Тетяна", "замовлення на GitHub");
assert(!kv.has("open"), "меню закрите");
// вкладене меню «Сайт»
calls.length = 0;
await send({ callback_query: { id: "s1", data: "m:site", from, message: msg } });
assert(JSON.stringify(calls).includes("m:per:site_content"), "підменю сайту");
calls.length = 0;
await send({ callback_query: { id: "s2", data: "m:per:site_content", from, message: msg } });
assert(JSON.stringify(calls).includes("rep:site_content:7") && JSON.stringify(calls).includes('"m:site"'), "періоди сайту, назад – у підменю");
assert(platFromAsk(askText("Іра", "site_content")) === "site_content", "інший період для сайту");
// інший період
calls.length = 0;
await send({ callback_query: { id: "4", data: "ask:all", from, message: msg } });
const ask = calls.find(([u]) => u.endsWith("sendMessage"))[1].text;
assert(platFromAsk(ask) === "all", "підказка");
calls.length = 0;
await send({ message: { message_id: 8, chat: { id: -100 }, from, text: "14", reply_to_message: { message_id: 99, from: { is_bot: true }, text: ask } } });
const gh2 = JSON.parse(Buffer.from(calls.find(([u]) => u.includes("github"))[1].inputs.update, "base64").toString());
assert(gh2.callback_query.data === "rep:all:14", "інший період → GitHub");
// інший період без Reply (як у гілках Telegram)
calls.length = 0;
await send({ callback_query: { id: "6", data: "ask:fb_white", from: { id: 42, first_name: "Павло" }, message: msg } });
calls.length = 0;
await send({ message: { message_id: 11, chat: { id: -100 }, from: { id: 42 }, text: "3", message_thread_id: 5 } });
const gh3 = calls.find(([u]) => u.includes("github"));
assert(gh3 && JSON.parse(Buffer.from(gh3[1].inputs.update, "base64").toString()).callback_query.data === "rep:fb_white:3", "число без Reply");
calls.length = 0;
await send({ message: { message_id: 12, chat: { id: -100 }, from: { id: 42 }, text: "3", message_thread_id: 5 } });
assert(!calls.some(([u]) => u.includes("github")), "друге число вже не замовляє");
// 14.12.2026: дата і проміжок, помилка, «Минулий місяць»
const ghData = () => { const g = calls.find(([u]) => u.includes("github")); return g && JSON.parse(Buffer.from(g[1].inputs.update, "base64").toString()).callback_query.data; };
calls.length = 0;
await send({ callback_query: { id: "d1", data: "ask:fb_yellow", from: { id: 43, first_name: "Таня" }, message: msg } });
calls.length = 0;
await send({ message: { message_id: 21, chat: { id: -100 }, from: { id: 43 }, text: "31.02", message_thread_id: 5 } });
assert(!ghData() && JSON.stringify(calls).includes("такої дати немає"), "помилкова дата – підказка, без замовлення");
calls.length = 0;
await send({ message: { message_id: 22, chat: { id: -100 }, from: { id: 43 }, text: "1.11–3.11", message_thread_id: 5 } });
assert(/^rep:fb_yellow:d\d{4}1101-\d{4}1103$/.test(ghData() || ""), "проміжок дат → GitHub");
calls.length = 0;
await send({ callback_query: { id: "d2", data: "mon:instagram", from, message: msg } });
assert(/^rep:instagram:d\d{8}-\d{8}$/.test(ghData() || ""), "минулий місяць → GitHub");
calls.length = 0;
await send({ callback_query: { id: "d3", data: "rep:fb_white:d20261203-20261203", from, message: msg } });
assert(ghData() === "rep:fb_white:d20261203-20261203", "кнопка з датою");
// чужі повідомлення – нічого
calls.length = 0;
await send({ message: { message_id: 9, chat: { id: -100 }, text: "привіт", message_thread_id: 407 } });
await send({ callback_query: { id: "5", data: "m:plat", from, message: { message_id: 1, chat: { id: -555 } } } });
assert(calls.length === 0, "чуже ігноруємо");
await send({ message: { message_id: 10, chat: { id: -100 }, text: "/start", message_thread_id: 5 } });
assert(calls.length === 1 && calls[0][0].includes("github"), "/start → GitHub");
// автоповернення меню
kv.set("open", JSON.stringify({ chat: -100, mid: 7, ts: Date.now() - 61000 })); calls.length = 0;
await w.scheduled({}, env);
assert(calls.length === 1 && !kv.has("open"), "повернення через хвилину");
kv.set("open", JSON.stringify({ chat: -100, mid: 7, ts: Date.now() })); calls.length = 0;
await w.scheduled({}, env);
assert(calls.length === 0, "не чіпати, поки гортають");
// 🔎 Аналіз статті: кнопка → підказка → посилання (без Reply) → GitHub отримує art:/шлях/
calls.length = 0;
await send({ callback_query: { id: "a1", data: "artask", from: { id: 77, first_name: "Таня" }, message: msg } });
assert(calls.some(([u, b]) => u.endsWith("sendMessage") && b.text.includes("посилання на статтю")), "підказка статті");
calls.length = 0;
await send({ message: { message_id: 8, chat: { id: -100 }, from: { id: 77, first_name: "Таня" },
  text: "https://acmc.ua/u-sinevo-mozhna/amp/?utm_source=x" } });
const ghA = calls.find(([u]) => u.includes("api.github.com"));
assert(ghA && JSON.parse(Buffer.from(ghA[1].inputs.update, "base64").toString()).callback_query.data === "art:/u-sinevo-mozhna/",
  "посилання → art:/шлях/");
calls.length = 0;
await send({ message: { message_id: 9, chat: { id: -100 }, from: { id: 78 }, text: "дивіться https://acmc.ua/x/" } });
assert(!calls.some(([u]) => u.includes("api.github.com")), "чуже посилання без підказки – ігноруємо");
// збій GitHub (500): три спроби, потім зрозуміле повідомлення
const realFetch = globalThis.fetch; let ghN = 0; calls.length = 0;
globalThis.fetch = async (url, o) => {
  if (String(url).includes("api.github.com")) { ghN++; return { status: 500, json: async () => ({}) }; }
  return realFetch(url, o);
};
await send({ callback_query: { id: "g1", data: "rep:site:7", from, message: msg } });
assert(ghN === 3 && JSON.stringify(calls).includes("GitHub тимчасово не працює"), "збій GitHub – 3 спроби і пояснення");
globalThis.fetch = realFetch;
// 17.12.2026: дата без підказки в гілці «Аналітика» → питання «для чого?» → кнопка → звіт
calls.length = 0; kv.clear();
await send({ message: { message_id: 20, message_thread_id: 5, chat: { id: -100 }, from: { id: 55, first_name: "Юлія" }, text: "1.12-2.12" } });
const ask2 = calls.find(([u, b]) => u.includes("sendMessage") && (b.text || "").includes("для чого?"));
assert(ask2 && ask2[1].text.includes("01.12–02.12") && ask2[1].reply_markup.inline_keyboard.flat().some((b) => b.callback_data === "pp:site_traffic"),
  "дата без підказки – питання з кнопками");
assert(!calls.some(([u]) => u.includes("api.github.com")), "до вибору кнопки звіт не замовляємо");
calls.length = 0;
await send({ callback_query: { id: "p1", data: "pp:site_traffic", from: { id: 77 }, message: { message_id: 99, chat: { id: -100 } } } });
assert(!calls.some(([u]) => u.includes("api.github.com")), "чужа людина кнопку не натисне");
await send({ callback_query: { id: "p2", data: "pp:site_traffic", from: { id: 55, first_name: "Юлія" }, message: { message_id: 99, chat: { id: -100 } } } });
const ghP = calls.find(([u]) => u.includes("api.github.com"));
assert(ghP && JSON.parse(Buffer.from(ghP[1].inputs.update, "base64").toString()).callback_query.data === "rep:site_traffic:d20261201-20261202",
  "кнопка → звіт за 01.12–02.12");
calls.length = 0;
await send({ message: { message_id: 21, message_thread_id: 5, chat: { id: -100 }, from: { id: 55 }, text: "14" } });
assert(!calls.some(([u, b]) => (b.text || "").includes("для чого?")), "просте число в розмові – не чіпаємо");
await send({ message: { message_id: 22, message_thread_id: 9, chat: { id: -100 }, from: { id: 55 }, text: "3.12" } });
assert(!calls.some(([u, b]) => (b.text || "").includes("для чого?")), "інші гілки – не чіпаємо");
// 17.12.2026: нічне чищення гілки «Аналітика»
kv.clear(); calls.length = 0;
await send({ message: { message_id: 501, message_thread_id: 5, chat: { id: -100 }, from: { id: 1 }, text: "привіт" } });
await send({ message: { message_id: 502, message_thread_id: 9, chat: { id: -100 }, from: { id: 1 }, text: "інша гілка" } });
assert(kv.has("cl:501") && !kv.has("cl:502"), "записуємо лише гілку «Аналітика»");
kv.set("cl:600", String(Date.now()));   // свіже – лишаємо
kv.set("cl:400", String(Date.now() - 5 * 3600 * 1000));
kv.set("cl:501", String(Date.now() - 5 * 3600 * 1000));
const tr = await w.fetch(new Request("https://x.dev/track", { method: "POST", headers: { "x-acmc-secret": sec }, body: JSON.stringify({ ids: [700] }) }), env, ctx);
assert(tr.status === 200 && kv.has("cl:700"), "/track із секретом");
const bad = await w.fetch(new Request("https://x.dev/track", { method: "POST", headers: { "x-acmc-secret": "no" }, body: "{}" }), env, ctx);
assert(bad.status === 403, "/track без секрету – ні");
calls.length = 0;
const cr = await cleanThread(env);
const del = calls.find(([u]) => u.includes("deleteMessages"));
assert(cr.found === 2 && del && del[1].message_ids.sort().join() === "400,501" && kv.has("cl:600") && kv.has("cl:700"), "чистимо старші за годину");
console.log("OK: усі перевірки пройдено");
