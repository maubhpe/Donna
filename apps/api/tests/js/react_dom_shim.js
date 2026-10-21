// Test-only (LA-CHIP-GHOSTS): just enough DOM for react-dom/client to reconcile a row.
// Minimal DOM for react-dom/client (elements, text, attributes, listeners). No layout.
class Node_ {
  constructor(doc, type, name) { this.ownerDocument = doc; this.nodeType = type; this.nodeName = name; this.childNodes = []; this.parentNode = null; }
  get firstChild() { return this.childNodes[0] || null; }
  get lastChild() { return this.childNodes[this.childNodes.length - 1] || null; }
  get nextSibling() { const p = this.parentNode; if (!p) return null; const i = p.childNodes.indexOf(this); return p.childNodes[i + 1] || null; }
  appendChild(c) { if (c.parentNode) c.parentNode.removeChild(c); c.parentNode = this; this.childNodes.push(c); return c; }
  insertBefore(c, ref) { if (!ref) return this.appendChild(c); if (c.parentNode) c.parentNode.removeChild(c); const i = this.childNodes.indexOf(ref); c.parentNode = this; this.childNodes.splice(i, 0, c); return c; }
  removeChild(c) { const i = this.childNodes.indexOf(c); if (i >= 0) this.childNodes.splice(i, 1); c.parentNode = null; return c; }
  addEventListener() {} removeEventListener() {}
  get textContent() { return this.nodeType === 3 ? this.data : this.childNodes.map((c) => c.textContent).join(""); }
  set textContent(v) { this.childNodes = []; if (v !== "" && v != null) this.appendChild(this.ownerDocument.createTextNode(String(v))); }
}
class Element_ extends Node_ {
  constructor(doc, tag) { super(doc, 1, tag.toUpperCase()); this.tagName = this.nodeName; this.localName = tag; this.namespaceURI = "http://www.w3.org/1999/xhtml"; this.attributes = {}; this.style = {}; }
  get children() { return this.childNodes.filter((c) => c.nodeType === 1); }
  setAttribute(k, v) { this.attributes[k] = String(v); } getAttribute(k) { return this.attributes[k] ?? null; }
  removeAttribute(k) { delete this.attributes[k]; } hasAttribute(k) { return k in this.attributes; }
}
class Text_ extends Node_ { constructor(doc, t) { super(doc, 3, "#text"); this.data = t; } get nodeValue() { return this.data; } set nodeValue(v) { this.data = v; } }
class Document_ extends Node_ {
  constructor() { super(null, 9, "#document"); this.ownerDocument = null; this.documentElement = this.createElement("html"); this.body = this.createElement("body"); this.documentElement.appendChild(this.body); this.appendChild(this.documentElement); this.defaultView = globalThis.window; }
  createElement(t) { const e = new Element_(this, t); return e; } createElementNS(_ns, t) { return this.createElement(t); }
  createTextNode(t) { return new Text_(this, t); } createComment(t) { const c = new Node_(this, 8, "#comment"); c.data = t; return c; }
  get activeElement() { return this.body; } getElementById() { return null; }
}
module.exports = function install() {
  globalThis.window = globalThis; const doc = new Document_(); globalThis.document = doc;
  globalThis.navigator = { userAgent: "node" }; globalThis.HTMLElement = Element_; globalThis.Node = Node_;
  globalThis.HTMLIFrameElement = class {}; globalThis.addEventListener = () => {}; globalThis.removeEventListener = () => {};
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  return doc;
};
