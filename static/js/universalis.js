/* Universalis now scrambles jsonpmass.js so only a browser can read it (the
   server-side JSON parse broke). Its script calls universalisCallback(data);
   we fill the server-rendered skeletons:
     [data-universalis]          box, shown once data arrives
     [data-u="day"]              plain text of data.day
     [data-u="Mass_G.source"]    .source / .heading -> text, .text -> HTML,
                                 .excerpt -> plain text clipped to data-clip chars
     [data-u-section="Mass_R2"]  removed when the day has no such reading
     [data-universalis-wait]     fallback message (starts hidden), shown if no
                                 data arrived by window load */
(function () {
  var done = false;
  window.addEventListener("load", function () {  // fires after deferred scripts ran or failed
    if (!done) document.querySelectorAll("[data-universalis-wait]").forEach(function (e) { e.hidden = false; });
  });

  function plain(html) {
    var d = document.createElement("div");
    d.innerHTML = html || "";
    return (d.textContent || "").replace(/\s+/g, " ").trim();
  }

  window.universalisCallback = function (data) {
    document.querySelectorAll("[data-universalis]").forEach(function (box) {
      box.querySelectorAll("[data-u-section]").forEach(function (el) {
        if (!data[el.getAttribute("data-u-section")]) el.remove();
      });
      box.querySelectorAll("[data-u]").forEach(function (el) {
        var path = el.getAttribute("data-u").split(".");
        if (path[0] === "day") { el.textContent = plain(data.day); return; }
        var sec = data[path[0]] || {}, field = path[1];
        if (field === "text") { el.innerHTML = sec.text || ""; return; }  // same trust as the old server-side |safe
        if (field === "excerpt") {
          var s = plain(sec.text), n = +el.getAttribute("data-clip") || 220;
          el.textContent = s.length > n ? "\u201c" + s.slice(0, n).replace(/\s+\S*$/, "") + "\u2026\u201d" : "\u201c" + s + "\u201d";
          return;
        }
        el.textContent = plain(sec[field]);  // decodes entities like &#8217;
        if (!el.textContent) el.remove();
      });
      var cr = data.copyright, crEl = box.querySelector("[data-u-copyright]");
      if (crEl && cr) crEl.innerHTML = typeof cr === "object" ? (cr.html || cr.text || "") : cr;
      box.hidden = false;
    });
    done = true;
    document.querySelectorAll("[data-universalis-wait]").forEach(function (e) { e.hidden = true; });
  };
})();
