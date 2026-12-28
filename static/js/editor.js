/* CampusRank Py — Lightweight Syntax-Highlighted Code Editor (Python, Java, SQL) */
(function () {
  'use strict';
  const KW = {
    python: new Set(['False','None','True','and','as','break','class','continue','def','elif','else','except','finally','for','from','if','import','in','is','lambda','not','or','pass','raise','return','try','while','with','yield']),
    java: new Set(['boolean','break','byte','case','catch','char','class','continue','default','do','double','else','false','final','finally','float','for','if','import','int','interface','long','new','null','package','private','protected','public','return','static','switch','this','throw','throws','true','try','void','while']),
    sql: new Set(['select','from','where','join','inner','left','right','on','and','or','not','in','is','null','as','distinct','group','by','having','order','asc','desc','limit','offset','union','all','with','case','when','then','else','end','over','partition','count','sum','avg','min','max','dense_rank','rank','row_number','exists']),
  };
  const esc = (s) => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
  function hi(code, lang) {
    const kws = KW[lang] || KW.python;
    const re = lang === 'sql'
      ? /(--[^\n]*|'(?:\\.|[^'\\])*'|\b\d+(?:\.\d+)?\b|\b[A-Za-z_][A-Za-z0-9_]*\b)/g
      : lang === 'python'
        ? /(#[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\b\d+(?:\.\d+)?\b|\b[A-Za-z_][A-Za-z0-9_]*\b)/g
        : /(\/\/[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\b\d+(?:\.\d+)?\b|\b[A-Za-z_][A-Za-z0-9_]*\b)/g;
    let out = '', last = 0, m;
    while ((m = re.exec(code)) !== null) {
      out += esc(code.slice(last, m.index));
      const t = m[0];
      if (t.startsWith('#') || t.startsWith('//') || t.startsWith('--')) out += `<span class="tk-cmt">${esc(t)}</span>`;
      else if (t.startsWith('"') || t.startsWith("'")) out += `<span class="tk-str">${esc(t)}</span>`;
      else if (/^\d/.test(t)) out += `<span class="tk-num">${esc(t)}</span>`;
      else if (kws.has(lang === 'sql' ? t.toLowerCase() : t)) out += `<span class="tk-kw">${esc(t)}</span>`;
      else out += esc(t);
      last = re.lastIndex;
    }
    return out + esc(code.slice(last)) + (code.endsWith('\n') ? ' ' : '');
  }

  class PyEditor {
    constructor(host, opts = {}) {
      this.lang = opts.language || 'python';
      this.onChange = opts.onChange || (() => {});
      this.onRun = opts.onRun || (() => {});
      this.root = document.createElement('div');
      this.root.className = 'py-editor';
      this.gutter = document.createElement('div');
      this.gutter.className = 'py-gutter';
      this.stack = document.createElement('div');
      this.stack.className = 'py-stack';
      this.pre = document.createElement('pre');
      this.pre.className = 'py-pre';
      this.ta = document.createElement('textarea');
      this.ta.className = 'py-ta';
      this.ta.spellcheck = false;
      this.stack.append(this.pre, this.ta);
      this.root.append(this.gutter, this.stack);
      host.innerHTML = '';
      host.appendChild(this.root);

      this.ta.setAttribute('aria-label','Code editor. Press Escape then Tab to leave.');
      this.ta.addEventListener('input', () => { this.sync(); this.onChange(this.ta.value); });
      ['copy', 'cut', 'paste', 'contextmenu'].forEach((ev) => {
        this.ta.addEventListener(ev, (e) => {
          e.preventDefault();
          if (window.pyToast) window.pyToast(`${ev} is disabled in the code editor.`, 'warn');
        });
      });
      this.stack.addEventListener('scroll', () => { this.gutter.scrollTop = this.stack.scrollTop; });
      this.ta.addEventListener('keydown', (e) => {
        if ((e.altKey && e.key.toLowerCase() === 'r') || (e.ctrlKey && e.key === 'Enter')) { e.preventDefault(); this.onRun(); return; }
        if (this.ta.readOnly) return;
        if (e.key === 'Escape') { this.releaseTab=true; return; }
        if (e.key === 'Tab' && (this.releaseTab || e.shiftKey)) { this.releaseTab=false; return; }
        if (e.key === 'Tab') { e.preventDefault(); this.ta.setRangeText('    ', this.ta.selectionStart, this.ta.selectionEnd, 'end'); this.sync(); this.onChange(this.ta.value); }
        else if (e.key === 'Enter') {
          e.preventDefault();
          const s = this.ta.selectionStart;
          const ls = this.ta.value.lastIndexOf('\n', s - 1) + 1;
          const line = this.ta.value.slice(ls, s);
          let ind = (line.match(/^[ \t]*/) || [''])[0];
          if (line.trim().endsWith(':') || line.trim().endsWith('{')) ind += '    ';
          this.ta.setRangeText('\n' + ind, s, this.ta.selectionEnd, 'end');
          this.sync(); this.onChange(this.ta.value);
        }
      });
      this.setValue(opts.value || '');
    }
    sync() {
      const n = this.ta.value.split('\n').length;
      this.gutter.innerHTML = Array.from({ length: n }, (_, i) => i + 1).join('<br>');
      this.pre.innerHTML = hi(this.ta.value, this.lang);
      this.ta.style.height = `${Math.max(this.stack.clientHeight, this.pre.scrollHeight + 40)}px`;
      this.ta.style.width = `${Math.max(this.stack.clientWidth, this.pre.scrollWidth + 40)}px`;
    }
    getValue() { return this.ta.value; }
    setValue(v) { this.ta.value = String(v ?? ''); this.sync(); }
    setLanguage(l) { this.lang = l; this.sync(); }
  }
  window.PyEditor = PyEditor;
})();
