// LA-CHIP-GHOSTS harness: real React (web-next node_modules) renders the composer chip row
// with the real lib/chip-keys.ts, then replays pick → send / New chat / Matter switch.
// Usage: node chip_row_harness.js <web-next dir> <fixed|bare>   → JSON on stdout.
const path = require("path");
const fs = require("fs");
const install = require("./react_dom_shim.js");
const [web, mode] = process.argv.slice(2);
install();
const req = (m) => require(path.join(web, "node_modules", m));
const React = req("react");
const { createRoot } = req("react-dom/client");
const ts = req("typescript");

// Real key helper, transpiled from source.
const src = fs.readFileSync(path.join(web, "lib", "chip-keys.ts"), "utf8");
const js = ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText;
const mod = { exports: {} };
new Function("module", "exports", js)(mod, mod.exports);
const keyFor = mode === "bare" ? (_menu, n) => n : mod.exports.chipMenuKey; // bare = pre-fix scheme

const h = React.createElement;
const picks = {}; // menu → pick(label): like Radix onValueChange on an uncontrolled Select
function Menu({ menu, placeholder, onPicked }) {
  const [value, setValue] = React.useState(""); // uncontrolled Select keeps its own value
  picks[menu] = (label) => { setValue(label); onPicked(); };
  return h("button", { "data-menu": menu }, value || placeholder);
}
let api = {};
function ChipRow() {
  const [keys, setKeys] = React.useState({ prompts: 0, playbook: 0, workflow: 0 });
  const [draft, setDraft] = React.useState("");
  const [matter, setMatter] = React.useState("m1");
  const [messages, setMessages] = React.useState([]);
  const bump = (m) => setKeys((k) => ({ ...k, [m]: k[m] + 1 })); // as in legal-assistant.tsx onValueChange
  api = { setDraft, setMatter, setMessages, draftRef: draft };
  return h("div", null,
    h("div", { id: "thread" }, messages.map((m, i) => h("p", { key: i }, m))),
    h("form", null,
      h("div", { id: "row" },
        h(Menu, { key: keyFor("prompts", keys.prompts), menu: "prompts", placeholder: "Prompts", onPicked: () => bump("prompts") }),
        h(Menu, { key: keyFor("playbook", keys.playbook), menu: "playbook", placeholder: "Playbook", onPicked: () => bump("playbook") }),
        h(Menu, { key: keyFor("workflow", keys.workflow), menu: "workflow", placeholder: "Workflow", onPicked: () => bump("workflow") }),
        h("div", null, h("button", null, "Use Library")),
        h("button", null, "Fill PDF Form")),
      h("textarea", { value: draft, readOnly: true }),
      h("span", null, matter)));
}

const warnings = [];
console.error = (...a) => { if (String(a[0]).includes("same key")) warnings.push("duplicate key"); };
const root = document.createElement("div");
document.body.appendChild(root);
const row = () => root.firstChild.childNodes[1].firstChild;
const labels = () => row().childNodes.map((n) => n.textContent);
const act = React.act;
act(() => root && createRoot(root).render(h(ChipRow)));

const PICK = { prompts: "Read/Show Matter Files", playbook: "DPA", workflow: "Governing law" };
const steps = [];
const snap = (label) => steps.push({ step: label, chips: labels() });
const pick = (m) => { act(() => picks[m](PICK[m])); act(() => api.setDraft(`text from ${m}`)); snap(`pick ${m}`); };
const send = () => { act(() => { api.setMessages((x) => [...x, "sent", "reply"]); api.setDraft(""); }); snap("send"); };
const newChat = () => { act(() => { api.setMessages([]); api.setDraft(""); }); snap("new chat"); };
const switchMatter = () => { act(() => { api.setMatter((m) => (m === "m1" ? "m2" : "m1")); api.setMessages([]); }); snap("switch matter"); };

snap("start");
for (const m of ["prompts", "playbook", "workflow"]) {
  pick(m); send();
  pick(m); newChat();
  pick(m); switchMatter();
}
// The user's sequence from the report, mixed and repeated.
for (const m of ["prompts", "playbook", "prompts", "workflow", "playbook", "playbook", "prompts"]) { pick(m); send(); }
process.stdout.write(JSON.stringify({ steps, warnings: warnings.length }));
