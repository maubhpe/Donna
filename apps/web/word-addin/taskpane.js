/* Donna Word task pane. Fetch only the Donna API. No Graph. No arbitrary URLs. */
(function () {
  "use strict";

  function placeholder(value) {
    if (!value) return true;
    return value.indexOf("{{") !== -1 || value.indexOf("}}") !== -1;
  }

  function configuredPublicUrl() {
    var el = document.querySelector('meta[name="donna-public-url"]');
    var raw = el ? (el.getAttribute("content") || "").trim() : "";
    if (placeholder(raw)) return "";
    return raw.replace(/\/$/, "");
  }

  function sameOrigin() {
    try {
      return window.location.origin;
    } catch (err) {
      return "";
    }
  }

  function allowedBases() {
    var bases = [];
    var origin = sameOrigin();
    if (origin && origin !== "null") bases.push(origin);
    var pub = configuredPublicUrl();
    if (pub) bases.push(pub);
    return bases;
  }

  function originOf(url) {
    var parsed = new URL(url, sameOrigin() || undefined);
    return parsed.origin;
  }

  function isAllowedUrl(url) {
    var target;
    try {
      target = originOf(url);
    } catch (err) {
      return false;
    }
    var bases = allowedBases();
    for (var i = 0; i < bases.length; i += 1) {
      try {
        if (originOf(bases[i]) === target) return true;
      } catch (err) {
        /* skip */
      }
    }
    return false;
  }

  function donnaPathOk(url) {
    var parsed = new URL(url, sameOrigin() || undefined);
    var path = parsed.pathname || "";
    return path === "/health" || path === "/ready" || path.indexOf("/v1/") === 0;
  }

  function donnaFetch(path, options) {
    var bases = allowedBases();
    if (!bases.length) {
      return Promise.reject(new Error("Donna API base is not configured (set app.public_url or serve same-origin)."));
    }
    var url;
    if (/^https?:\/\//i.test(path)) {
      url = path;
    } else {
      url = bases[0] + (path.charAt(0) === "/" ? path : "/" + path);
    }
    if (!isAllowedUrl(url)) {
      return Promise.reject(new Error("Refusing fetch: destination is not the Donna API (same-origin or app.public_url)."));
    }
    if (!donnaPathOk(url)) {
      return Promise.reject(new Error("Refusing fetch: path is not a Donna API route."));
    }
    return fetch(url, options || {});
  }

  function show(text) {
    var out = document.getElementById("out");
    if (out) out.textContent = text;
  }

  function ping() {
    show("Checking…");
    donnaFetch("/health", { method: "GET", credentials: "include" })
      .then(function (res) {
        return res.text().then(function (body) {
          show("HTTP " + res.status + "\n" + body);
        });
      })
      .catch(function (err) {
        show(String(err && err.message ? err.message : err));
      });
  }

  function bind() {
    var btn = document.getElementById("ping");
    if (btn) btn.addEventListener("click", ping);
  }

  if (typeof Office !== "undefined" && Office.onReady) {
    Office.onReady(function () {
      bind();
    });
  } else {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", bind);
    } else {
      bind();
    }
  }

  window.donnaFetch = donnaFetch;
})();
