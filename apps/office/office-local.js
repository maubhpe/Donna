/* Local Office.js adapter. No Microsoft CDN. No Graph. No Microsoft 365 cloud calls.
   When Word injects the real Office host object, that object is used.
   Otherwise a no-cloud shim lets the task pane run in a browser for local testing. */
(function (root) {
  "use strict";
  function ready(cb) {
    if (root.Office && typeof root.Office.onReady === "function" && root.Office._donnaShim !== true) {
      return root.Office.onReady(cb);
    }
    if (typeof cb === "function") {
      var host = (root.Office && root.Office.context && root.Office.context.host) || "Word";
      cb({ host: host, platform: "pc" });
    }
    return Promise.resolve({ host: "Word", platform: "pc" });
  }
  if (!root.Office) {
    root.Office = {
      _donnaShim: true,
      onReady: ready,
      HostType: { Word: "Word" },
      CoercionType: { Text: "text", Html: "html", Ooxml: "ooxml" },
      AsyncResultStatus: { Succeeded: "succeeded", Failed: "failed" },
      context: {
        document: {
          setSelectedDataAsync: function (text, opts, callback) {
            var err = { message: "Office host not present; insert only works inside Word" };
            if (typeof callback === "function") {
              callback({ status: "failed", error: err });
            }
          },
          getSelectedDataAsync: function (_coercion, callback) {
            var err = { message: "Office host not present" };
            if (typeof callback === "function") {
              callback({ status: "failed", error: err });
            }
          }
        }
      }
    };
  } else if (typeof root.Office.onReady !== "function") {
    root.Office.onReady = ready;
  }
})(window);
