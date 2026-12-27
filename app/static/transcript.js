export function stamp(ms) {
  const total = Math.floor(ms / 1000);
  return [Math.floor(total / 60), total % 60].map((n) => String(n).padStart(2, "0")).join(":");
}

export class Transcript {
  constructor(sid, terms, scroll, follow) {
    this.sid = sid;
    this.scroll = scroll;
    this.lines = scroll.firstElementChild;
    this.follow = follow;
    this.next = 1;
    this.auto = true;
    this.lines.replaceChildren();
    this.hint = this.add("hint");
    this.hint.textContent = "Ждём начала речи…";
    const words = terms
      .split("\n")
      .slice(0, 80)
      .map((t) => t.split("=").at(-1).trim())
      .filter(Boolean)
      .map((s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    this.pattern = words.length
      ? new RegExp("(?<![\\p{L}\\d])(" + words.join("|") + ")(?![\\p{L}\\d])", "giu")
      : null;
    scroll.onscroll = () => {
      this.auto = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 6;
      follow.hidden = this.auto;
      if (!this.auto) scroll.style.clipPath = "";
      else this.trim();
    };
    follow.hidden = true;
    follow.onclick = () => this.bottom();
  }
  bottom() {
    this.auto = true;
    this.follow.hidden = true;
    this.scroll.scrollTop = this.scroll.scrollHeight;
    this.trim();
  }
  // Hide only the cut-off portion of a line at the top during automatic scrolling.
  trim() {
    const top = this.scroll.getBoundingClientRect().top;
    let cut = 0;
    if (this.scroll.scrollTop > 0) {
      for (let p = this.lines.lastElementChild; p; p = p.previousElementSibling) {
        const box = p.getBoundingClientRect();
        if (box.top >= top) continue;
        if (box.bottom <= top) break;
        if (p.dataset.time && getComputedStyle(p, "::before").position === "static") {
          const labelTop = box.top + parseFloat(getComputedStyle(p).paddingTop);
          const labelBottom = labelTop + parseFloat(getComputedStyle(p, "::before").lineHeight);
          if (labelTop < top && labelBottom > top) cut = labelBottom - top;
        }
        const text = document.createRange();
        text.selectNodeContents(p.firstElementChild || p);
        for (const rect of text.getClientRects()) {
          if (rect.top < top - 1 && rect.bottom > top - 2) cut = Math.max(cut, rect.bottom - top + 2);
        }
        break;
      }
    }
    this.scroll.style.clipPath = cut ? `inset(${Math.ceil(cut)}px 0 0)` : "";
  }
  add(cls) {
    const p = document.createElement("p");
    p.className = cls;
    this.lines.append(p);
    if (this.lines.children.length > 240) {
      const first = this.lines.firstElementChild;
      const h = first.offsetHeight;
      first.remove();
      if (!this.auto) this.scroll.scrollTop -= h;
    }
    return p;
  }
  gap(label) {
    if (this.checking) this.checking.node.className = "";
    this.checking = null;
    this.partial?.remove();
    this.partial = null;
    this.hint.remove();
    this.add("gap").textContent = label;
    if (this.auto) this.bottom();
  }
  put(f) {
    const reviewed = f.final && this.checking?.id === f.id;
    if (f.sid !== this.sid || (!reviewed && f.id !== this.next)) return false;
    this.hint.remove();
    const p = reviewed ? this.checking.node : (this.partial ??= this.add("partial"));
    if (!p.dataset.time) p.dataset.time = stamp(f.ms);
    if (p.textContent !== f.text) {
      const span = document.createElement("span");
      p.replaceChildren(span);
      const parts = this.pattern ? f.text.split(this.pattern) : [f.text];
      parts.forEach((s, i) => {
        if (i % 2) {
          const mark = document.createElement("mark");
          mark.textContent = s;
          span.append(mark);
        } else span.append(s);
      });
    }
    if (f.final && f.uncertain?.length && p.firstElementChild) {
      const uncertain = new Set(f.uncertain);
      // Vosk provides word positions only after the end of an utterance.
      const queue = document.createTreeWalker(p.firstElementChild, NodeFilter.SHOW_TEXT);
      const nodes = [];
      while (queue.nextNode()) nodes.push(queue.currentNode);
      let index = 0;
      for (const node of nodes) {
        const pieces = node.data.split(/(\s+)/).map((word) => {
          if (!word.trim() || !uncertain.has(index++)) return word;
          const el = document.createElement("u");
          el.textContent = word;
          el.title = "Низкая уверенность распознавания";
          return el;
        });
        node.replaceWith(...pieces);
      }
    }
    if (f.final || f.review) {
      if (!f.text) p.remove();
      p.className = f.review ? "reviewing" : "";
      if (f.review) this.checking = { node: p, id: f.id };
      if (reviewed) this.checking = null;
      else {
        this.partial = null;
        this.next++;
      }
    }
    if (this.auto) this.bottom();
    return true;
  }
  clear() {
    this.checking = null;
    this.lines.replaceChildren();
    this.scroll.style.clipPath = "";
    this.scroll.onscroll = this.follow.onclick = null;
    this.partial = null;
  }
}
