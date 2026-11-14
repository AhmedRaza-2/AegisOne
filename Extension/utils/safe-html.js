/**
 * AegisOne — safe HTML for everything the extension draws INSIDE web pages (docs/SECURITY_REVIEW.md).
 *
 * Warnings, badges and tooltips are built from strings that can be attacker-influenced: the link a phishing e-mail
 * contains, the page title, the factors and AI summary the server returns (which quote page text). Assigning them with
 * innerHTML on a page such as Gmail would let a crafted link run script there (inline event handlers run in the PAGE).
 *
 *   setSafeHTML(el, html)  parses the markup inside an inert <template> (nothing loads or runs there), removes script-
 *                          capable elements, every on* attribute and javascript:/vbscript:/data:text/html URLs, then
 *                          moves the cleaned nodes into el. Inline style attributes (used for the look) are kept.
 *   esc(s)                 escapes text for display inside markup (so a URL containing "<b>" shows as text).
 */

const DROP = new Set(["SCRIPT", "IFRAME", "FRAME", "FRAMESET", "OBJECT", "EMBED", "APPLET", "LINK", "META", "BASE", "FORM",
  "NOSCRIPT", "TEMPLATE", "PORTAL"]);
const URL_ATTRS = new Set(["href", "src", "xlink:href", "action", "formaction", "background", "poster", "data", "codebase"]);
const BAD_URL = /^(javascript|vbscript|data:text\/html|data:image\/svg)/;

export function sanitizeFragment(root) {
  const doc = root.ownerDocument || document;
  const walker = doc.createTreeWalker(root, NodeFilter.SHOW_ELEMENT);
  const kill = [];
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    if (DROP.has(n.tagName.toUpperCase())) { kill.push(n); continue; }
    for (const a of Array.from(n.attributes)) {
      const name = a.name.toLowerCase();
      const v = (a.value || "").toLowerCase().replace(/[\s\u0000-\u001f]+/g, "");
      if (name.startsWith("on") || name === "srcdoc" || name === "formaction") n.removeAttribute(a.name);
      else if (URL_ATTRS.has(name) && BAD_URL.test(v)) n.removeAttribute(a.name);
    }
  }
  kill.forEach((k) => k.remove());
  return root;
}

export function setSafeHTML(el, html) {
  const t = document.createElement("template");
  t.innerHTML = String(html ?? "");
  sanitizeFragment(t.content);
  el.replaceChildren(t.content);
  return el;
}

const _MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => _MAP[c]);
}
