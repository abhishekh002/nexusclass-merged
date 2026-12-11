/* Render Studio notes as safe Markdown with KaTeX equations. */
window.NXStudioNotes = (() => {
  let markdown;

  function escaped(source, index) {
    let count = 0;
    while (index > 0 && source[--index] === "\\") count++;
    return count % 2 === 1;
  }

  function inlineMath(state, silent) {
    const { src, pos, posMax } = state;
    const bracketed = src.startsWith("\\(", pos);
    if (!bracketed && (src[pos] !== "$" || src[pos + 1] === "$" || src[pos - 1] === "$")) return false;
    const openLength = bracketed ? 2 : 1;
    const begin = pos + openLength;
    const close = bracketed ? "\\)" : "$";
    const lineEnd = src.indexOf("\n", begin);
    const limit = Math.min(posMax, begin + 4100, lineEnd === -1 ? posMax : lineEnd);
    if (begin >= limit || (!bracketed && /\s/.test(src[begin]))) return false;

    let end = src.indexOf(close, begin);
    while (end !== -1 && end + close.length <= limit) {
      if (!escaped(src, end) && (bracketed || (!/\s/.test(src[end - 1]) && !/\d|\$/.test(src[end + 1] || "")))) {
        break;
      }
      end = src.indexOf(close, end + close.length);
    }
    if (end <= begin || end + close.length > limit || !src.slice(begin, end).trim()) return false;
    if (!silent) state.push("studio_math_inline", "span", 0).content = src.slice(begin, end);
    state.pos = end + close.length;
    return true;
  }

  function blockMath(state, first, last, silent) {
    if (state.sCount[first] - state.blkIndent >= 4) return false;
    const readLine = (line) => state.src.slice(state.bMarks[line] + state.tShift[line], state.eMarks[line]);
    const opening = readLine(first);
    const close = opening.startsWith("$$") ? "$$" : opening.startsWith("\\[") ? "\\]" : null;
    if (!close) return false;

    const lines = [];
    let length = 0;
    for (let line = first; line < last; line++) {
      const fragment = (line === first ? opening.slice(2) : readLine(line)).trimEnd();
      const end = fragment.length - close.length;
      const finished = fragment.endsWith(close) && !escaped(fragment, end);
      lines.push(finished ? fragment.slice(0, end) : fragment);
      length += fragment.length + 1;
      if (length > 4096) return false;
      if (!finished) continue;

      const formula = lines.join("\n").trim();
      if (!formula) return false;
      if (silent) return true;
      const token = state.push("studio_math_block", "div", 0);
      token.content = formula;
      token.map = [first, line + 1];
      state.line = line + 1;
      return true;
    }
    return false;
  }

  function makeParser() {
    const parser = window.markdownit({ html: false, linkify: false });
    parser.disable("image");
    parser.validateLink = (url) => /^https?:\/\//i.test(url);
    parser.renderer.rules.link_open = (tokens, index, options, env, renderer) => {
      tokens[index].attrSet("target", "_blank");
      tokens[index].attrSet("rel", "noopener noreferrer");
      return renderer.renderToken(tokens, index, options);
    };
    parser.inline.ruler.before("escape", "studio_math_inline", inlineMath);
    parser.block.ruler.before("fence", "studio_math_block", blockMath, { alt: ["paragraph", "blockquote"] });

    function renderMath(formula, displayMode) {
      let rendered;
      try {
        rendered = window.katex.renderToString(formula, {
          displayMode,
          output: "htmlAndMathml",
          trust: false,
          maxExpand: 500,
          maxSize: 20,
          strict: "ignore",
        });
      } catch {
        rendered = "<code>" + parser.utils.escapeHtml(formula) + "</code>";
      }
      return displayMode
        ? '<div class="studio-equation" tabindex="0">' + rendered + "</div>\n"
        : '<span class="studio-inline-math">' + rendered + "</span>";
    }

    parser.renderer.rules.studio_math_inline = (tokens, index) => renderMath(tokens[index].content, false);
    parser.renderer.rules.studio_math_block = (tokens, index) => renderMath(tokens[index].content, true);
    return parser;
  }

  function renderInto(element, text) {
    if (!window.markdownit) {
      element.innerHTML = window.NX.renderMarkdown(text);
      return;
    }
    markdown ??= makeParser();
    element.innerHTML = markdown.render(String(text ?? ""));
    for (const table of element.querySelectorAll("table")) {
      const wrapper = document.createElement("div");
      wrapper.className = "studio-table-scroll";
      wrapper.tabIndex = 0;
      table.replaceWith(wrapper);
      wrapper.appendChild(table);
    }
  }

  return { renderInto };
})();

