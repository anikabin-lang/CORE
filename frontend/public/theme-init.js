/* Runs before the app loads so the page opens in the right language, theme and palette.
   It is a separate file (not inline) so the Content Security Policy can forbid inline scripts.
   The Shell keeps these attributes in step once it mounts. */
(function () {
  var h = document.documentElement;
  try {
    var lang = localStorage.getItem("core.language");
    h.lang = lang === "hi" ? "hi" : "en";
  } catch (e) {
    h.lang = "en";
  }
  var p = location.pathname;
  if (p !== "/" && p.indexOf("/orgs/") !== 0) {
    // The public pages headline in the display serif: fetch it now, not after the CSS.
    var f = document.createElement("link");
    f.rel = "preload";
    f.as = "font";
    f.type = "font/woff2";
    f.href = "/fonts/fraunces-latin.woff2";
    f.crossOrigin = "anonymous";
    document.head.appendChild(f);
    return;
  }
  var get = function (k, ok, d) {
    try {
      var v = localStorage.getItem(k);
      return ok.indexOf(v) >= 0 ? v : d;
    } catch (e) {
      return d;
    }
  };
  h.setAttribute("data-ws", "");
  h.setAttribute("data-theme", get("core.workspace.theme", ["light", "dark"], "light"));
  h.setAttribute(
    "data-palette",
    get("core.workspace.palette", ["pastel", "mono", "ocean", "sage"], "pastel"),
  );
})();
