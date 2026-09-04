/* Donna Word task pane. Talks only to the local Donna /v1 API on the same origin
   (or configured loopback API). No Graph, no Microsoft 365 cloud, no web_search,
   no fetch of public URLs. Insert/cite use POST /v1/office/insert, POST /v1/office/cite,
   GET /v1/files/{id}/span. */
(function () {
  "use strict";

  var apiOrigin = "";
  var token = "";
  var useRelative = true;
  var state = { matters: [], outputs: [], threads: [], messages: [], pins: [], lastAssist: null };

  var FORBIDDEN_HOSTS = [
    "graph.microsoft.com",
    "appsforoffice.microsoft.com",
    "login.microsoftonline.com",
    "cdn.office.net",
    "api.openai.com"
  ];

  function $(id) { return document.getElementById(id); }

  function showError(msg) {
    var el = $("error");
    if (!msg) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.hidden = false;
    el.textContent = msg;
  }

  function hostnameOf(url) {
    try {
      return (new URL(url, (window.location && window.location.href) || "http://127.0.0.1")).hostname.toLowerCase();
    } catch (e) {
      return "";
    }
  }

  function assertLocalOrigin(origin) {
    if (!origin) return;
    var host = hostnameOf(origin);
    if (!host) throw new Error("invalid API origin");
    if (FORBIDDEN_HOSTS.indexOf(host) >= 0 || host.indexOf("graph.microsoft") >= 0) {
      throw new Error("graph host refused");
    }
    var here = (window.location && window.location.hostname) ? window.location.hostname.toLowerCase() : "";
    var loopback = host === "127.0.0.1" || host === "localhost" || host === "::1";
    var same = here && host === here;
    if (!loopback && !same) {
      throw new Error("public host refused");
    }
  }

  function apiUrl(path) {
    if (path.indexOf("http://") === 0 || path.indexOf("https://") === 0) {
      assertLocalOrigin(path);
      var absHost = hostnameOf(path);
      if (FORBIDDEN_HOSTS.indexOf(absHost) >= 0) throw new Error("graph host refused");
      return path;
    }
    if (useRelative || !apiOrigin) return path;
    assertLocalOrigin(apiOrigin);
    return apiOrigin.replace(/\/$/, "") + path;
  }

  function headers(json) {
    var h = {};
    if (json) h["Content-Type"] = "application/json";
    if (token) h.Authorization = "Bearer " + token;
    return h;
  }

  function get(path) {
    return fetch(apiUrl(path), { headers: headers(false) }).then(function (r) {
      return r.json().then(function (body) {
        if (!r.ok) throw new Error(body.detail || ("HTTP " + r.status));
        return body;
      });
    });
  }

  function post(path, body) {
    return fetch(apiUrl(path), {
      method: "POST",
      headers: headers(true),
      body: JSON.stringify(body || {})
    }).then(function (r) {
      return r.json().then(function (payload) {
        if (!r.ok) throw new Error(payload.detail || ("HTTP " + r.status));
        return payload;
      });
    });
  }

  function fillSelect(sel, items, labelFn, valueFn) {
    sel.innerHTML = "";
    if (!items.length) {
      var empty = document.createElement("option");
      empty.value = "";
      empty.textContent = "(none)";
      sel.appendChild(empty);
      return;
    }
    items.forEach(function (item) {
      var opt = document.createElement("option");
      opt.value = valueFn(item);
      opt.textContent = labelFn(item);
      sel.appendChild(opt);
    });
  }

  function insertText(text) {
    return new Promise(function (resolve, reject) {
      if (!window.Office || !Office.context || !Office.context.document) {
        reject(new Error("Word host is not available"));
        return;
      }
      Office.context.document.setSelectedDataAsync(
        text,
        { coercionType: Office.CoercionType.Text },
        function (result) {
          if (result.status === Office.AsyncResultStatus.Succeeded) resolve();
          else reject(new Error((result.error && result.error.message) || "insert failed"));
        }
      );
    });
  }

  function selected(sel) {
    return sel.value || "";
  }

  function currentOutput() {
    var id = selected($("outputs"));
    for (var i = 0; i < state.outputs.length; i++) {
      if (state.outputs[i].id === id) return state.outputs[i];
    }
    return null;
  }

  function showPins(pins) {
    state.pins = pins || [];
    var el = $("pins");
    if (!el) return;
    if (!state.pins.length) {
      el.textContent = "No citation pins.";
      return;
    }
    el.textContent = state.pins.map(function (p) {
      return (p.filename || "vault") +
        " file_id=" + (p.file_id || "") +
        " ordinal=" + (p.ordinal != null ? p.ordinal : "") +
        " start=" + (p.start != null ? p.start : "") +
        " end=" + (p.end != null ? p.end : "");
    }).join("\n");
  }

  function spanQuery(pin) {
    var qs = [];
    if (pin.chunk_id) qs.push("chunk_id=" + encodeURIComponent(pin.chunk_id));
    if (pin.ordinal != null && pin.ordinal !== "") qs.push("ordinal=" + encodeURIComponent(pin.ordinal));
    if (pin.locator) qs.push("locator=" + encodeURIComponent(pin.locator));
    if (pin.start != null && pin.start !== "") qs.push("start=" + encodeURIComponent(pin.start));
    if (pin.end != null && pin.end !== "") qs.push("end=" + encodeURIComponent(pin.end));
    return qs.length ? ("?" + qs.join("&")) : "";
  }

  function fetchSpan(pin) {
    if (!pin || !pin.file_id) return Promise.resolve(pin);
    return get("/v1/files/" + encodeURIComponent(pin.file_id) + "/span" + spanQuery(pin)).then(function (span) {
      var live = span.pin || {};
      return {
        file_id: span.file_id || live.file_id || pin.file_id,
        chunk_id: span.chunk_id || live.chunk_id || pin.chunk_id,
        ordinal: span.ordinal != null ? span.ordinal : (live.ordinal != null ? live.ordinal : pin.ordinal),
        start: span.start != null ? span.start : (live.start != null ? live.start : pin.start),
        end: span.end != null ? span.end : (live.end != null ? live.end : pin.end),
        filename: span.filename || live.filename || pin.filename,
        locator: span.locator || live.locator || pin.locator,
        snippet: live.snippet || span.span || pin.snippet || "",
        span: span.span || ""
      };
    });
  }

  function citePin(matterId, pin) {
    return post("/v1/office/cite", {
      matter_id: matterId,
      file_id: pin.file_id || "",
      chunk_id: pin.chunk_id || "",
      ordinal: pin.ordinal,
      locator: pin.locator || "",
      start: pin.start,
      end: pin.end,
      filename: pin.filename || "",
      quote: pin.snippet || pin.quote || ""
    }).then(function (body) {
      return body.pin || pin;
    });
  }

  function attachPins(matterId, pins, withCite) {
    var list = pins || [];
    var jobs = list.map(function (pin) {
      var step = withCite ? citePin(matterId, pin) : Promise.resolve(pin);
      return step.then(fetchSpan);
    });
    if (!jobs.length) return Promise.resolve([]);
    return Promise.all(jobs);
  }

  function mergePinMetadata(text, pins) {
    if (!pins || !pins.length) return text;
    var meta = pins.map(function (p) {
      return "Donna pin file_id=" + (p.file_id || "") +
        " ordinal=" + (p.ordinal != null ? p.ordinal : "") +
        " start=" + (p.start != null ? p.start : "") +
        " end=" + (p.end != null ? p.end : "");
    }).join("\n");
    if (text.indexOf("Donna pin file_id=") >= 0) return text;
    return text + "\n\n" + meta;
  }

  function loadMatter() {
    var id = selected($("matters"));
    if (!id) return Promise.resolve();
    return get("/v1/matters/" + encodeURIComponent(id)).then(function (data) {
      state.outputs = data.outputs || [];
      state.threads = data.conversations || [];
      fillSelect($("outputs"), state.outputs, function (o) { return o.filename; }, function (o) { return o.id; });
      fillSelect($("threads"), state.threads, function (c) { return c.title + " (" + (c.model_name || "unconfigured") + ")"; }, function (c) { return c.id; });
      var preview = $("preview");
      var out = currentOutput();
      preview.textContent = out && (out.text_body || out.filename) ? (out.text_body || out.filename) : "No output text yet.";
      $("model-line").textContent = "Thread model: " + ((state.threads[0] && state.threads[0].model_name) || "unconfigured");
      var tid = selected($("threads"));
      if (!tid) {
        state.messages = [];
        return;
      }
      return get("/v1/conversations/" + encodeURIComponent(tid) + "/messages").then(function (body) {
        state.messages = body.messages || [];
      });
    });
  }

  function signedIn(on) {
    $("login").hidden = on;
    $("workspace").hidden = !on;
  }

  function boot() {
    return fetch("config.json", { cache: "no-store" }).then(function (r) {
      return r.json();
    }).then(function (cfg) {
      apiOrigin = cfg.api_origin || cfg.origin || "";
      assertLocalOrigin(apiOrigin);
      var here = window.location && window.location.origin ? window.location.origin.replace(/\/$/, "") : "";
      var configured = apiOrigin.replace(/\/$/, "");
      useRelative = !configured || !here || configured === here;
      $("origin-line").textContent = "Local API: " + (useRelative ? (here || "same origin") : apiOrigin) +
        " (Donna /v1 only). No Graph. No Microsoft 365 cloud.";
    });
  }


  function readOpenDocument() {
    return new Promise(function (resolve, reject) {
      if (!window.Office || !Office.context || !Office.context.document || !Office.context.document.getFileAsync) {
        // Fallback: body text via getSelectedDataAsync on whole doc is host-dependent;
        // prefer getFileAsync when available, else empty → API will refuse.
        if (Office && Office.context && Office.context.document && Office.context.document.body) {
          try {
            Office.context.document.body.getTextAsync(function (result) {
              if (result.status === Office.AsyncResultStatus.Succeeded) {
                resolve(String(result.value || ""));
              } else {
                reject(new Error((result.error && result.error.message) || "read document failed"));
              }
            });
            return;
          } catch (e) { /* fall through */ }
        }
        reject(new Error("Word document API unavailable"));
        return;
      }
      // Text slice via body API when present (Office.js Word)
      if (typeof Word !== "undefined" && Word.run) {
        Word.run(function (context) {
          var body = context.document.body;
          context.load(body, "text");
          return context.sync().then(function () {
            resolve(String(body.text || ""));
          });
        }).catch(function (err) {
          reject(err);
        });
        return;
      }
      reject(new Error("Cannot read open document text"));
    });
  }

  function runGraph(mode) {
    showError("");
    var matterId = selected($("matters"));
    if (!matterId) { showError("No matter selected"); return; }
    var query = ($("assist-query") && $("assist-query").value) || "";
    var libraryOn = $("library-on") && $("library-on").checked;
    readOpenDocument().then(function (docText) {
      if (!(docText || "").trim()) {
        throw new Error("Open document is empty — Donna needs document context (not a bare /chat wrap)");
      }
      return post("/v1/office/assist", {
        matter_id: matterId,
        query: query,
        document_text: docText,
        library_on: !!libraryOn,
        mode: mode || "assist",
        playbook_key: "nda"
      });
    }).then(function (payload) {
      if (!payload.used_document_context) {
        throw new Error("Server did not acknowledge document context");
      }
      state.lastAssist = payload;
      state.pins = payload.pins || payload.citations || [];
      showPins(state.pins);
      $("preview").textContent = payload.text || "(empty)";
      $("model-line").textContent = "Graph: " + (payload.graph || mode) +
        " · doc chars " + (payload.document_chars || 0) +
        " · Library " + (payload.library_on ? "on" : "off");
    }).catch(function (err) {
      showError(err.message || String(err));
    });
  }

  function insertAssistResult() {
    showError("");
    if (!state.lastAssist || !(state.lastAssist.text || "").trim()) {
      showError("Run with open doc first");
      return;
    }
    var pins = state.lastAssist.pins || state.lastAssist.citations || [];
    var text = mergePinMetadata(state.lastAssist.text || "", pins);
    insertText(text).then(function () {
      showPins(pins);
    }).catch(function (err) {
      showError(err.message || String(err));
    });
  }

  function runInsert(mode) {
    showError("");
    var matterId = selected($("matters"));
    if (!matterId) { showError("No matter selected"); return; }
    var body = {
      matter_id: matterId,
      mode: mode,
      output_id: selected($("outputs")) || null,
      conversation_id: selected($("threads")) || null
    };
    post("/v1/office/insert", body).then(function (payload) {
      var withCite = mode === "citations";
      return attachPins(matterId, payload.pins || [], withCite).then(function (pins) {
        showPins(pins);
        var text = mergePinMetadata(payload.text || "", pins);
        return insertText(text);
      });
    }).then(function () {
      showError("");
    }).catch(function (err) {
      showError(err.message || String(err));
    });
  }

  $("signin").addEventListener("click", function () {
    showError("");
    post("/v1/auth/token", {
      email: $("email").value,
      password: $("password").value,
      label: "word-addin"
    }).then(function (body) {
      token = body.token;
      signedIn(true);
      return get("/v1/matters");
    }).then(function (body) {
      state.matters = body.matters || [];
      fillSelect($("matters"), state.matters, function (m) { return m.title; }, function (m) { return m.id; });
      return loadMatter();
    }).catch(function (err) {
      showError(err.message || String(err));
    });
  });

  $("signout").addEventListener("click", function () {
    token = "";
    signedIn(false);
  });

  $("matters").addEventListener("change", function () {
    showError("");
    loadMatter().catch(function (err) { showError(err.message); });
  });
  $("threads").addEventListener("change", function () {
    showError("");
    loadMatter().catch(function (err) { showError(err.message); });
  });
  $("outputs").addEventListener("change", function () {
    var out = currentOutput();
    $("preview").textContent = out && (out.text_body || out.filename) ? (out.text_body || out.filename) : "No output text yet.";
  });

  $("insert-output").addEventListener("click", function () { runInsert("output"); });
  $("insert-cite").addEventListener("click", function () { runInsert("citations"); });
  $("insert-message").addEventListener("click", function () { runInsert("answer"); });
  if ($("run-assist")) $("run-assist").addEventListener("click", function () { runGraph("assist"); });
  if ($("request-redline")) $("request-redline").addEventListener("click", function () { runGraph("redline"); });
  if ($("insert-assist")) $("insert-assist").addEventListener("click", function () { insertAssistResult(); });

  Office.onReady(function () {
    boot().catch(function (err) { showError(err.message || String(err)); });
  });
})();
