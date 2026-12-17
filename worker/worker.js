// «Прийомна» кнопок аналітики (8.12.2026) – замість сценарію Make «АКМЦ – кнопки аналітики».
// Безкоштовно: Cloudflare Workers (до 100 000 запитів на добу), Make-кредити не витрачаються.
//
// Telegram надсилає сюди все, що бачить бот аналітики. Більшість повідомлень Суперчату просто ігноруємо.
// Меню «📊 Замовити звіт → соцмережа → період» гортається тут миттєво (без GitHub);
// лише коли обрано період – запускаємо на GitHub задачу «Аналітика на вимогу» (ondemand.py + analytics.py).
// Меню саме повертається на початок через ~1 хв без дій (щохвилинна перевірка, cron).
//
// Секрети Worker (їх ставить workflow «Кнопки аналітики – Cloudflare», вручну не чіпати):
//   BOT_TOKEN – ключ бота аналітики; GH_TOKEN – ключ GitHub із правом запускати задачі; CHAT_ID – Суперчат.
// Сховище MENU (KV) – яке меню відкрите й коли його востаннє гортали.

const REPO = "Anti-Crisis-Media-Center/deepstate-tracker";
const WORKFLOW = "analytics-ondemand.yml";
const THREAD = 5; // гілка «Аналітика»
const RESET_SEC = 60;

const PLATFORMS = [
  ["fb_yellow", "🟡 Жовта FB"], ["fb_white", "⚪ Біла FB"], ["instagram", "📸 Instagram"],
  ["threads", "🧵 Threads"], ["tiktok", "🎵 TikTok"], ["youtube", "▶️ YouTube"],
  ["telegram", "✈️ Telegram"], ["site", "🌐 Сайт"], ["prime", "⏰ Коли публікувати"],
];
// 11.12.2026 (Юля): кнопку «🗂 Усе» прибрано з меню – ~10 повідомлень підряд забивали гілку.
// Внутрішньо «all» лишається: /report N і старі кнопки в уже надісланих повідомленнях працюють.
const NAME_ALL = [["all", "🗂 Усе"]];
// 9.12.2026 (Юля): «Сайт» – вкладене меню, щоб кожен брав своє і звіт був коротший
const SITE = [
  ["site_traffic", "🚪 Відвідування і джерела"], ["site_content", "💛 Що заходить (теми)"],
  ["site_audience", "👥 Аудиторія: хто й як читає"], ["site", "🗂 Повний звіт сайту"],
];
const NAME = Object.fromEntries([...PLATFORMS, ...SITE, ...NAME_ALL]);

const btn = (text, data) => ({ text, callback_data: data });

export function mainKb() {
  return { inline_keyboard: [[btn("📊 Замовити звіт", "m:plat")]] };
}

export function platKb() {
  const rows = [];
  for (let i = 0; i < PLATFORMS.length; i += 2) {
    rows.push(PLATFORMS.slice(i, i + 2).map(([k, n]) => btn(n, k === "site" ? "m:site" : k === "prime" ? "rep:prime:90" : `m:per:${k}`)));
  }
  rows.push([btn("🔎 Аналіз статті", "artask")]);   // 11.12.2026 (запит Тані): одна стаття за посиланням
  rows.push([btn("← Назад", "m:main")]);
  return { inline_keyboard: rows };
}

// 11.12.2026: «🔎 Аналіз статті» – посилання → шлях «/назва-статті/» (без /amp/, параметрів і домену)
export const ART_ASK = "надішліть посилання на статтю acmc.ua";
export function articlePath(text) {
  const m = /(?:https?:\/\/)?(?:www\.)?acmc\.(?:ua|com\.ua)(\/[^\s?#]*)/i.exec(text || "");
  if (!m) return null;
  // 11.12.2026: адреси бувають з апострофом (%e2%80%99) – лишаємо їх закодованими, лише ASCII
  let p = m[1];
  try { p = encodeURI(decodeURI(p)); } catch (e) { /* лишаємо як є */ }
  p = p.replace(/\/amp\/?$/, "/");
  if (!p.endsWith("/")) p += "/";
  if (p === "/" || !/^\/[A-Za-z0-9\-_\/.%~]+\/$/.test(p) || p.length > 300) return null;
  return p;
}

export function siteKb() {
  return { inline_keyboard: [...SITE.map(([k, n]) => [btn(n, `m:per:${k}`)]), [btn("← Назад", "m:plat")]] };
}

export function perKb(plat) {
  return { inline_keyboard: [
    [btn("Доба", `rep:${plat}:1`), btn("7 днів", `rep:${plat}:7`), btn("30 днів", `rep:${plat}:30`)],
    [btn("📅 Минулий місяць", `mon:${plat}`), btn("✏️ Інший період", `ask:${plat}`)],
    [btn("← Назад", plat.startsWith("site") ? "m:site" : "m:plat")],
  ] };
}

// 17.12.2026 (Юля): дату написали без підказки «Інший період» – питаємо, для чого звіт.
// Кнопки ведуть на «pp:<майданчик>», сам період бот пам'ятає 10 хв для того, хто написав.
export function pendingKb() {
  const plats = PLATFORMS.filter(([k]) => k !== "site" && k !== "prime");
  const rows = [];
  for (let i = 0; i < plats.length; i += 2) rows.push(plats.slice(i, i + 2).map(([k, n]) => btn(n, `pp:${k}`)));
  for (const [k, n] of SITE) rows.push([btn(`🌐 ${n.replace(/^\S+\s/, "")}`, `pp:${k}`)]);
  rows.push([btn("✖️ Скасувати", "pp:x")]);
  return { inline_keyboard: rows };
}
const dm = (d) => `${String(d.getUTCDate()).padStart(2, "0")}.${String(d.getUTCMonth() + 1).padStart(2, "0")}`;
export const perLabel = (p) => (+p.from === +p.to ? dm(p.from) : `${dm(p.from)}–${dm(p.to)}`);

// Підказка «Інший період»: з її тексту потім дізнаємося, про яку соцмережу питали.
export function askText(who, plat) {
  return `✏️ ${who}, за який період зробити звіт «${NAME[plat]}»? ` +
    "Напишіть кількість днів (14), дату (3.12) або проміжок (3.12–12.12) – до 90 днів, не пізніше вчора.";
}

// 14.12.2026 (Юля): звіт за конкретні дати. Дата за Києвом як Date опівночі UTC.
const DAY = 86400000;
export function kyivToday(now = new Date()) {
  const s = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Kyiv", year: "numeric", month: "2-digit", day: "2-digit" })
    .format(now);
  return new Date(`${s}T00:00:00Z`);
}
const ymd = (d) => d.toISOString().slice(0, 10).replace(/-/g, "");
export const periodKey = (f, t) => `d${ymd(f)}-${ymd(t)}`;

export function lastMonth(today) {
  const first = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), 1));
  const to = new Date(first.getTime() - DAY);
  return { from: new Date(Date.UTC(to.getUTCFullYear(), to.getUTCMonth(), 1)), to };
}

// «14» → {days}; «3.12», «3.12.2026», «3.12–12.12», «3.12 - 12.12», «3.12 до 12.12» → {from,to,key};
// помилка – {error}; не схоже на період – null.
export function parsePeriod(text, today) {
  const t = (text || "").trim().replace(/\s+/g, " ");
  let m = /^(\d{1,3})$/.exec(t);
  if (m) return { days: Math.max(1, Math.min(90, +m[1])) };
  const D = "(\\d{1,2})[./](\\d{1,2})(?:[./](\\d{2,4}))?";
  m = new RegExp(`^${D}(?:\\s*(?:[-‐‑‒–—―−]|до|по)\\s*${D})?$`).exec(t);
  if (!m) return null;
  const yday = new Date(today.getTime() - DAY);
  const mk = (d, mo, y) => {
    let year = y ? (+y < 100 ? 2000 + +y : +y) : today.getUTCFullYear();
    let dt = new Date(Date.UTC(year, +mo - 1, +d));
    if (dt.getUTCMonth() !== +mo - 1 || dt.getUTCDate() !== +d) return null;
    if (!y && dt > today) dt = new Date(Date.UTC(year - 1, +mo - 1, +d));   // сьогодні лишаємо – далі підкажемо
    return dt;
  };
  let f = mk(m[1], m[2], m[3]);
  const to = m[4] ? mk(m[4], m[5], m[6]) : f;
  if (!f || !to) return { error: "такої дати немає" };
  if (to < f && !m[3] && f.getUTCMonth() > to.getUTCMonth()) f = new Date(Date.UTC(f.getUTCFullYear() - 1, f.getUTCMonth(), f.getUTCDate()));
  if (to < f) return { error: "перша дата пізніша за другу" };
  if (to > yday) return { error: "за сьогодні дані ще не повні – оберіть вчора або раніше" };
  if ((to - f) / DAY + 1 > 90) return { error: "проміжок – не довше за 90 днів" };
  return { from: f, to, key: periodKey(f, to) };
}

export function platFromAsk(text) {
  const m = /звіт «(.+?)»\?/.exec(text || "");
  if (!m) return null;
  const hit = [...PLATFORMS, ...SITE, ...NAME_ALL].find(([, n]) => n === m[1]);
  return hit ? hit[0] : null;
}

function who(u) {
  return [u?.first_name, u?.last_name].filter(Boolean).join(" ").trim() || "хтось";
}

async function tg(env, method, data) {
  const r = await fetch(`https://api.telegram.org/bot${env.BOT_TOKEN}/${method}`, {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(data),
  });
  const j = await r.json().catch(() => ({ ok: false }));
  if (method === "sendMessage" && data.message_thread_id === THREAD && j?.result?.message_id) await track(env, j.result.message_id);
  return j;
}

// 17.12.2026 (Юля): щоночі о 3:00 гілка «Аналітика» очищується. Telegram дає боту видаляти лише до 48 год,
// тому чистимо щодня. Бот не бачить історії – записуємо номер кожного повідомлення гілки (крім закріпленого меню).
export const CLEAN_HOUR = 3;          // за Києвом
const CLEAN_KEEP_MS = 3600 * 1000;    // повідомлення за останню годину лишаємо
async function track(env, mid) {
  if (!mid) return;
  await env.MENU.put(`cl:${mid}`, String(Date.now()), { expirationTtl: 50 * 3600 });
}
export function kyivHour(now = new Date()) {
  return +new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Kyiv", hour: "2-digit", hour12: false }).format(now) % 24;
}
export async function cleanThread(env, now = Date.now()) {
  const ids = [];
  let cursor;
  do {
    const l = await env.MENU.list({ prefix: "cl:", cursor });
    for (const k of l.keys) {
      const ts = +(await env.MENU.get(k.name) || 0);
      if (now - ts >= CLEAN_KEEP_MS) ids.push(+k.name.slice(3));
    }
    cursor = l.list_complete ? null : l.cursor;
  } while (cursor);
  let gone = 0;
  for (let i = 0; i < ids.length; i += 100) {
    const part = ids.slice(i, i + 100);
    const r = await tg(env, "deleteMessages", { chat_id: env.CHAT_ID, message_ids: part });
    if (r.ok) gone += part.length;
    for (const id of part) await env.MENU.delete(`cl:${id}`);
  }
  return { found: ids.length, gone };
}

function b64(s) {
  const bytes = new TextEncoder().encode(s);
  let bin = "";
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin);
}

// Те саме, що робив Make: передати оновлення Telegram задачі на GitHub.
// 10.12.2026: GitHub інколи сам «падає» (500 на будь-який запуск) – пробуємо тричі, а в повідомленні
// розрізняємо збій GitHub і нашу помилку. Повертає true (успіх), "down" (збій на боці GitHub) або false.
async function dispatch(env, update, tries = 3) {
  let status = 0;
  for (let i = 0; i < tries; i++) {
    if (i) await new Promise((res) => setTimeout(res, 4000));
    try {
      const r = await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches`, {
        method: "POST",
        headers: {
          authorization: `Bearer ${env.GH_TOKEN}`, accept: "application/vnd.github+json",
          "user-agent": "acmc-analytics-worker", "content-type": "application/json",
        },
        body: JSON.stringify({ ref: "main", inputs: { update: b64(JSON.stringify(update)) } }),
      });
      status = r.status;
    } catch (e) {
      status = 599;
    }
    if (status === 204 || status === 200) return true;
    if (status < 500) return false;   // 401/403/404/422 – наша помилка (ключ, файл), повтор не допоможе
  }
  return "down";
}

async function setMenu(env, chat, mid, kb, open) {
  await tg(env, "editMessageReplyMarkup", { chat_id: chat, message_id: mid, reply_markup: kb });
  if (open) await env.MENU.put("open", JSON.stringify({ chat, mid, ts: Date.now() }));
  else await env.MENU.delete("open");
}

// Звіт: GitHub отримує «натискання» у звичному для ondemand.py вигляді (без id – відповідь уже дали тут).
async function order(env, chat, plat, days, from) {   // days – число або «dYYYYMMDD-YYYYMMDD»
  return orderData(env, chat, `rep:${plat}:${days}`, from);
}

async function orderData(env, chat, data, from) {
  const ok = await dispatch(env, { callback_query: { data, from, message: { chat: { id: chat } } } });
  if (ok === "down") {
    await tg(env, "sendMessage", { chat_id: chat, message_thread_id: THREAD, disable_notification: true,
      text: "⚠️ GitHub тимчасово не працює (збій на їхньому боці, не в нас). Спробуйте замовити звіт за пів години." });
    return false;
  }
  if (!ok) {
    await tg(env, "sendMessage", { chat_id: chat, message_thread_id: THREAD, disable_notification: true,
      text: "⚠️ Не вдалося замовити звіт. Спробуйте ще раз за хвилину; не вийде – напишіть Юлі." });
  }
  return ok;
}

async function onCallback(env, cq) {
  const msg = cq.message || {};
  const chat = msg.chat?.id;
  if (env.CHAT_ID && String(chat) !== String(env.CHAT_ID)) return;
  const mid = msg.message_id;
  const data = cq.data || "";
  let m;
  if (data === "m:main") {
    await tg(env, "answerCallbackQuery", { callback_query_id: cq.id });
    await setMenu(env, chat, mid, mainKb(), false);
  } else if (data === "m:plat") {
    await tg(env, "answerCallbackQuery", { callback_query_id: cq.id });
    await setMenu(env, chat, mid, platKb(), true);
  } else if (data === "m:site") {
    await tg(env, "answerCallbackQuery", { callback_query_id: cq.id });
    await setMenu(env, chat, mid, siteKb(), true);
  } else if ((m = /^m:per:([a-z_]+)$/.exec(data)) && NAME[m[1]]) {
    await tg(env, "answerCallbackQuery", { callback_query_id: cq.id });
    await setMenu(env, chat, mid, perKb(m[1]), true);
  } else if ((m = /^ask:([a-z_]+)$/.exec(data)) && NAME[m[1]]) {
    await tg(env, "answerCallbackQuery", { callback_query_id: cq.id });
    await setMenu(env, chat, mid, mainKb(), false);
    const sent = await tg(env, "sendMessage", { chat_id: chat, message_thread_id: THREAD, disable_notification: true,
      text: askText(who(cq.from), m[1]),
      reply_markup: { force_reply: true, selective: true, input_field_placeholder: "14, 3.12 або 3.12–12.12" } });
    // 8.12.2026: у гілках Telegram відповідь часто йде не як Reply – запам'ятовуємо, хто й про що питав (10 хв)
    await env.MENU.put(`ask:${chat}:${cq.from?.id}`, JSON.stringify({ plat: m[1], mid: sent?.result?.message_id }),
      { expirationTtl: 600 });
  } else if ((m = /^mon:([a-z_]+)$/.exec(data)) && NAME[m[1]]) {   // 14.12.2026: «📅 Минулий місяць»
    await tg(env, "answerCallbackQuery", { callback_query_id: cq.id, text: "Прийнято, звіт буде приблизно за хвилину" });
    await setMenu(env, chat, mid, mainKb(), false);
    const lm = lastMonth(kyivToday());
    await order(env, chat, m[1], periodKey(lm.from, lm.to), cq.from);
  } else if ((m = /^pp:([a-z_]+)$/.exec(data))) {   // 17.12.2026: відповідь на «звіт за … – для чого?»
    const key = `pp:${chat}:${cq.from?.id}`;
    const raw = await env.MENU.get(key);
    if (!raw) {
      await tg(env, "answerCallbackQuery", { callback_query_id: cq.id, show_alert: true,
        text: "Ця кнопка – для того, хто написав дату, або вона вже застаріла (10 хв). Напишіть дату ще раз." });
      return;
    }
    const st = JSON.parse(raw);
    await env.MENU.delete(key);
    await tg(env, "deleteMessage", { chat_id: chat, message_id: mid || st.mid });
    if (m[1] === "x" || !NAME[m[1]]) { await tg(env, "answerCallbackQuery", { callback_query_id: cq.id }); return; }
    await tg(env, "answerCallbackQuery", { callback_query_id: cq.id, text: "Прийнято, звіт буде приблизно за хвилину" });
    await order(env, chat, m[1], st.key, cq.from);
  } else if (data === "artask") {
    await tg(env, "answerCallbackQuery", { callback_query_id: cq.id });
    await setMenu(env, chat, mid, mainKb(), false);
    const sent = await tg(env, "sendMessage", { chat_id: chat, message_thread_id: THREAD, disable_notification: true,
      text: `🔎 ${who(cq.from)}, ${ART_ASK} у відповідь на це повідомлення.`,
      reply_markup: { force_reply: true, selective: true, input_field_placeholder: "https://acmc.ua/…" } });
    await env.MENU.put(`art:${chat}:${cq.from?.id}`, JSON.stringify({ mid: sent?.result?.message_id }),
      { expirationTtl: 600 });
  } else if ((m = /^rep:(?:([a-z_]+):)?(\d+|d\d{8}-\d{8})$/.exec(data))) {
    await tg(env, "answerCallbackQuery", { callback_query_id: cq.id, text: "Прийнято, звіт буде приблизно за хвилину" });
    await setMenu(env, chat, mid, mainKb(), false);
    await order(env, chat, m[1] || "all", m[2].startsWith("d") ? m[2] : Math.max(1, Math.min(90, +m[2])), cq.from);
  } else {
    // старі кнопки (до 8.12) – показуємо нове меню
    await tg(env, "answerCallbackQuery", { callback_query_id: cq.id });
    await setMenu(env, chat, mid, mainKb(), false);
  }
}

async function onMessage(env, msg) {
  const chat = msg.chat?.id;
  if (env.CHAT_ID && String(chat) !== String(env.CHAT_ID)) return;
  if (msg.message_thread_id === THREAD && !msg.pinned_message) await track(env, msg.message_id);
  const text = (msg.text || "").trim();
  const reply = msg.reply_to_message;
  // 🔎 посилання від людини, яку щойно попросили (Reply не обов'язковий) або відповідь на підказку
  const path = articlePath(text);
  if (path && msg.from?.id) {
    const key = `art:${chat}:${msg.from.id}`;
    const raw = await env.MENU.get(key);
    const isReply = reply?.from?.is_bot && (reply.text || "").includes(ART_ASK);
    if (raw || isReply) {
      const st = raw ? JSON.parse(raw) : {};
      await env.MENU.delete(key);
      const del = st.mid || (isReply ? reply.message_id : null);
      if (del) await tg(env, "deleteMessage", { chat_id: chat, message_id: del });
      await orderData(env, chat, `art:${path}`, msg.from);
      return;
    }
  }
  // число днів, дата чи проміжок від людини, якій щойно поставили питання (Reply не обов'язковий)
  const per = parsePeriod(text, kyivToday());
  const replyPlat = reply?.from?.is_bot ? platFromAsk(reply.text) : null;
  if (per && (msg.from?.id || replyPlat)) {
    const key = `ask:${chat}:${msg.from?.id}`;
    const raw = msg.from?.id ? await env.MENU.get(key) : null;
    if (raw || replyPlat) {
      const st = raw ? JSON.parse(raw) : { plat: replyPlat, mid: reply?.message_id };
      if (per.error) {   // підказка лишається – можна написати ще раз
        await tg(env, "sendMessage", { chat_id: chat, message_thread_id: THREAD, disable_notification: true,
          reply_parameters: { message_id: msg.message_id, allow_sending_without_reply: true },
          text: `⚠️ Не вийшло: ${per.error}. Напишіть ще раз, напр. 14, 3.12 або 3.12–12.12.` });
        return;
      }
      await env.MENU.delete(key);
      if (st.mid) await tg(env, "deleteMessage", { chat_id: chat, message_id: st.mid });
      await order(env, chat, st.plat, per.days ?? per.key, msg.from);
      return;
    }
  }
  // 17.12.2026: дата чи проміжок у гілці «Аналітика» без підказки – питаємо, для чого звіт
  // (лише дати з крапкою; просте число в розмові не чіпаємо)
  if (per && /[./]/.test(text) && msg.message_thread_id === THREAD && msg.from?.id && !reply?.from?.is_bot) {
    const base = { chat_id: chat, message_thread_id: THREAD, disable_notification: true,
      reply_parameters: { message_id: msg.message_id, allow_sending_without_reply: true } };
    if (per.error) {
      await tg(env, "sendMessage", { ...base, text: `⚠️ Не вийшло: ${per.error}. Напишіть ще раз, напр. 3.12 або 3.12–12.12.` });
      return;
    }
    const sent = await tg(env, "sendMessage", { ...base, reply_markup: pendingKb(),
      text: `📊 ${who(msg.from)}, звіт за ${perLabel(per)} – для чого?` });
    await env.MENU.put(`pp:${chat}:${msg.from.id}`, JSON.stringify({ key: per.key, mid: sent?.result?.message_id }),
      { expirationTtl: 600 });
    return;
  }
  if (reply?.from?.is_bot && /^(\d+)/.test(text)) return dispatch(env, { message: msg }); // старі підказки
  // /start у гілці «Аналітика» (повернути меню) і /report N – як раніше, через GitHub
  if (/^\/(start|buttons|knopky)(@\w+)?\b/.test(text) && msg.message_thread_id === THREAD) return dispatch(env, { message: msg });
  if (/^\/report(@\w+)?\s+\d+/.test(text)) return dispatch(env, { message: msg });
  // усе інше в Суперчаті – не наше, нічого не робимо
}

async function secret(env) {
  const h = await crypto.subtle.digest("SHA-256", new TextEncoder().encode("acmc:" + env.BOT_TOKEN));
  return [...new Uint8Array(h)].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 48);
}

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    if (url.pathname === "/install") {
      // Перемкнути бота на цю «прийомну» (викликає workflow після встановлення; повторний виклик нічого не ламає)
      const r = await tg(env, "setWebhook", { url: `${url.origin}/tg`, secret_token: await secret(env),
        allowed_updates: ["message", "callback_query"], drop_pending_updates: true });
      return new Response(JSON.stringify(r), { headers: { "content-type": "application/json" } });
    }
    if (url.pathname === "/tg" && req.method === "POST") {
      if (req.headers.get("x-telegram-bot-api-secret-token") !== (await secret(env))) {
        return new Response("forbidden", { status: 403 });
      }
      const u = await req.json().catch(() => ({}));
      ctx.waitUntil((async () => {
        try {
          if (u.callback_query) await onCallback(env, u.callback_query);
          else if (u.message) await onMessage(env, u.message);
        } catch (e) { console.log("Помилка:", e && e.stack || e); }
      })());
      return new Response("ok");
    }
    if (url.pathname === "/track" && req.method === "POST") {   // 17.12.2026: звіти з GitHub – теж на нічне чищення
      if (req.headers.get("x-acmc-secret") !== (await secret(env))) return new Response("forbidden", { status: 403 });
      const b = await req.json().catch(() => ({}));
      for (const id of (b.ids || []).slice(0, 50)) await track(env, +id);
      return new Response("ok");
    }
    return new Response("АКМЦ: кнопки аналітики працюють.");
  },
  // щохвилини: меню, яке не гортали понад хвилину, повертаємо до «📊 Замовити звіт»
  async scheduled(event, env) {
    const now = new Date(event?.scheduledTime || Date.now());
    if (kyivHour(now) === CLEAN_HOUR) {
      const day = now.toISOString().slice(0, 10);
      if ((await env.MENU.get("cleaned")) !== day) {
        await env.MENU.put("cleaned", day, { expirationTtl: 3 * 86400 });
        const r = await cleanThread(env, now.getTime());
        console.log("Нічне чищення «Аналітики»:", JSON.stringify(r));
      }
    }
    const raw = await env.MENU.get("open");
    if (!raw) return;
    const st = JSON.parse(raw);
    if (Date.now() - st.ts < RESET_SEC * 1000) return;
    await tg(env, "editMessageReplyMarkup", { chat_id: st.chat, message_id: st.mid, reply_markup: mainKb() });
    await env.MENU.delete("open");
  },
};
