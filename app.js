"use strict";

const form = document.getElementById("receipt-form");
const example = document.getElementById("example");
const result = document.getElementById("result");
const details = document.getElementById("details");
const statusLine = document.getElementById("status");

const unavailablePrices = {
  unsupported: "هذا الرمز خارج قائمة الأصول التي تتوفر لها بيانات تسعير في الأداة.",
  no_time: "وقت الكتلة غير متاح لتحديد السعر التاريخي.",
  no_observation: "لم يتوفر رصد للسعر خلال الساعتين السابقتين لوقت المعاملة.",
  provider_error: "تعذّر الحصول على السعر التاريخي من CoinGecko.",
};

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function literal(text, className = "code") {
  const node = element("bdi", text, className);
  node.dir = "ltr";
  return node;
}

function utc(seconds) {
  if (seconds === null || seconds === undefined) return null;
  const date = new Date(seconds * 1000);
  if (Number.isNaN(date.getTime())) return null;
  return date.toISOString().replace("T", " ").replace(".000Z", " UTC");
}

function detailRow(label, content) {
  const row = element("div", undefined, "row");
  const value = element("dd");
  value.append(content);
  row.append(element("dt", label), value);
  return row;
}

function tokenCard(token) {
  const card = element("article", undefined, "token");
  const header = element("div", undefined, "token-head");
  header.append(literal("+" + token.amount, "value"));
  header.append(token.symbol ? literal(token.symbol) : element("span", "وحدة بحسب منازل الرمز العشرية"));
  const data = element("dl");
  data.append(detailRow("عنوان الرمز (Mint)", literal(token.mint)));
  if (token.price_state === "available" && token.quote && token.estimated_usd != null) {
    data.append(detailRow("القيمة التقديرية", literal(token.estimated_usd + " USD")));
    data.append(detailRow("سعر الوحدة", literal(token.quote.usd + " USD")));
    const time = utc(token.quote.timestamp);
    data.append(detailRow("وقت رصد السعر", time ? literal(time) : "غير متاح"));
  } else {
    data.append(detailRow("القيمة بالدولار", "غير متاحة"));
  }
  card.append(header, data);
  if (!token.symbol) {
    card.append(element("p", "قد تعرض المحفظة عددًا مختلفًا للرموز التي تستخدم مُضاعف عرض متغيرًا.", "reason"));
  }
  if (token.price_state !== "available") {
    card.append(element("p", unavailablePrices[token.price_state] || "لا تتوفر بيانات للسعر.", "reason"));
  }
  return card;
}

function showReceipt(receipt, isExample) {
  if (!receipt || !Array.isArray(receipt.tokens) || typeof receipt.signature !== "string") {
    throw new Error("صيغة الإيصال الوارد غير صالحة.");
  }
  const meta = element("dl", undefined, "metadata");
  const time = utc(receipt.block_time);
  meta.append(
    detailRow("معرّف المعاملة", literal(receipt.signature)),
    detailRow("عنوان المالك", literal(receipt.owner)),
    detailRow("رقم الفتحة (Slot)", literal(String(receipt.slot))),
    detailRow("وقت الكتلة", time ? literal(time) : "غير متاح"),
  );
  const explorer = element("a", "افتح المعاملة في Solana Explorer ↗");
  explorer.href = "https://explorer.solana.com/tx/" + encodeURIComponent(receipt.signature);
  explorer.target = "_blank";
  explorer.rel = "noreferrer";
  const gains = element("div");
  if (receipt.tokens.length === 0) {
    gains.append(element("p", "لم تظهر زيادة صافية في رموز SPL لهذا العنوان ضمن المعاملة.", "empty"));
  } else {
    receipt.tokens.forEach((token) => gains.append(tokenCard(token)));
  }
  document.getElementById("kind").textContent = isExample ? "مثال عام محفوظ" : "فحص مباشر";
  details.replaceChildren(meta, explorer, element("h3", "صافي الزيادة في الرصيد"), gains);
  result.hidden = false;
}

async function loadReceipt(isExample) {
  const buttons = form.querySelectorAll("button");
  buttons.forEach((button) => { button.disabled = true; });
  form.setAttribute("aria-busy", "true");
  statusLine.dataset.error = "false";
  statusLine.textContent = isExample ? "جارٍ فتح المثال العام…" : "جارٍ التحقق من المعاملة…";
  result.hidden = true;
  try {
    const options = { cache: "no-store" };
    if (!isExample) {
      options.method = "POST";
      options.headers = { "Content-Type": "application/json" };
      options.body = JSON.stringify({
        signature: form.elements.signature.value.trim(),
        owner: form.elements.owner.value.trim(),
      });
    }
    const response = await fetch(isExample ? "/api/example" : "/api/receipt", options);
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(typeof payload.error === "string" ? payload.error : "تعذّر إكمال الفحص.");
    }
    showReceipt(payload, isExample);
    statusLine.textContent = isExample ? "تم تحميل المثال العام." : "اكتمل فحص المعاملة.";
    result.focus();
  } catch (error) {
    const fallback = "تعذّر الاتصال بخدمة الإيصالات المحلية أو قراءة استجابتها.";
    statusLine.textContent = error instanceof TypeError || error instanceof SyntaxError
      ? fallback : error.message || fallback;
    statusLine.dataset.error = "true";
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
    form.removeAttribute("aria-busy");
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  loadReceipt(false);
});
example.addEventListener("click", () => loadReceipt(true));
