// Minimal, safe Markdown for model answers: escape first, then add a small set of tags.
(function () {
  function esc(s) { return s.replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
  function inline(s) {
    return s
      .replace(/`([^`\n]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>");
  }
  function render(text) {
    const out = [];
    const parts = String(text).replace(/\r\n/g, "\n").split(/^```[^\n]*\n?/m);
    parts.forEach((part, i) => {
      if (i % 2 === 1) { out.push("<pre><code>" + esc(part.replace(/\n$/, "")) + "</code></pre>"); return; }
      const lines = esc(part).split("\n");
      let list = null, para = [];
      const flushPara = () => { if (para.length) { out.push("<p>" + inline(para.join("<br>")) + "</p>"); para = []; } };
      const flushList = () => { if (list) { out.push("<" + list.tag + ">" + list.items.map(x => "<li>" + inline(x) + "</li>").join("") + "</" + list.tag + ">"); list = null; } };
      for (const line of lines) {
        const h = line.match(/^(#{1,4})\s+(.*)$/);
        const ul = line.match(/^\s*[-*•]\s+(.*)$/);
        const ol = line.match(/^\s*\d+[.)]\s+(.*)$/);
        if (h) { flushPara(); flushList(); out.push((h[1].length <= 2 ? "<h3>" : "<h4>") + inline(h[2]) + (h[1].length <= 2 ? "</h3>" : "</h4>")); }
        else if (ul || ol) {
          flushPara();
          const tag = ul ? "ul" : "ol";
          if (!list || list.tag !== tag) { flushList(); list = { tag, items: [] }; }
          list.items.push((ul || ol)[1]);
        } else if (!line.trim()) { flushPara(); flushList(); }
        else { flushList(); para.push(line); }
      }
      flushPara(); flushList();
    });
    return out.join("");
  }
  window.PrismMarkdown = { render, esc };
})();
