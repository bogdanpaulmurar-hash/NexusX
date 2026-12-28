# -*- coding: utf-8 -*-
"""
In-page JavaScript snippets shared by both recorder engines.

Every snippet is a *function body* ending in ``return …``:
  • Selenium: ``driver.execute_script(SNIPPET)``
  • Playwright: ``page.evaluate(as_function(SNIPPET))``
"""


def as_function(body: str) -> str:
    return "() => {" + body + "\n}"


# Readable page text as Markdown: headings, paragraphs, lists, tables, code blocks, links.
# Walks open shadow roots; skips hidden elements, scripts and styles. Capped at ~2 MB.
PAGE_MARKDOWN_JS = r"""
const SKIP = new Set(['SCRIPT','STYLE','NOSCRIPT','TEMPLATE','SVG','CANVAS','IFRAME','OBJECT','EMBED','LINK','META','HEAD']);
const INLINE = new Set(['A','ABBR','B','BDI','BDO','CITE','CODE','DATA','DFN','EM','I','KBD','LABEL','MARK','Q','S','SAMP',
  'SMALL','SPAN','STRONG','SUB','SUP','TIME','U','VAR','WBR','BR','IMG','INPUT','SELECT','BUTTON','FONT','DEL','INS']);
const LIMIT = 2000000;
const out = []; let size = 0; let buf = '';
const ws = s => (s || '').replace(/[ \t\r\n\u00a0]+/g, ' ');
function hidden(el) {
  if (el.hidden || el.getAttribute('aria-hidden') === 'true') return true;
  const st = getComputedStyle(el);
  return st.display === 'none' || st.visibility === 'hidden';
}
function push(s) { if (size > LIMIT) return; out.push(s); size += s.length; }
function flush() { const t = buf.replace(/[ \t]+\n/g, '\n').replace(/ {2,}/g, ' ').trim(); if (t) push(t + '\n'); buf = ''; }
function inline(n) {
  let s = '';
  const kids = n.shadowRoot ? [...n.shadowRoot.childNodes, ...n.childNodes] : n.childNodes;
  for (const c of kids) {
    if (c.nodeType === 3) { s += ws(c.textContent); continue; }
    if (c.nodeType !== 1 || SKIP.has(c.tagName) || hidden(c)) continue;
    const t = c.tagName;
    if (t === 'BR') s += '\n';
    else if (t === 'A') { const x = inline(c).trim(); const h = c.href || '';
      s += x ? (h && !h.startsWith('javascript:') ? '[' + x + '](' + h + ')' : x) : ''; }
    else if (t === 'CODE' || t === 'KBD' || t === 'SAMP') { const x = c.textContent.trim(); s += x ? '`' + x + '`' : ''; }
    else if (t === 'STRONG' || t === 'B') { const x = inline(c).trim(); s += x ? '**' + x + '**' : ''; }
    else if (t === 'EM' || t === 'I') { const x = inline(c).trim(); s += x ? '*' + x + '*' : ''; }
    else if (t === 'IMG') { if (c.alt) s += '[image: ' + ws(c.alt).trim() + ']'; }
    else if (t === 'INPUT') { if (c.type !== 'password' && c.type !== 'hidden' && c.value) s += ' [' + ws(c.value).trim() + '] '; }
    else s += inline(c);
  }
  return s;
}
function cell(c) { return ws(inline(c)).trim().replace(/\|/g, '\\|'); }
function table(t) {
  const rows = [...t.rows].filter(r => !hidden(r));
  if (!rows.length) return;
  const w = Math.max(...rows.map(r => r.cells.length));
  rows.forEach((r, i) => {
    const cells = [...r.cells].map(cell);
    while (cells.length < w) cells.push('');
    push('| ' + cells.join(' | ') + ' |\n');
    if (i === 0) push('|' + ' --- |'.repeat(w) + '\n');
  });
  push('\n');
}
function list(l, depth) {
  let i = 0;
  for (const li of l.children) {
    if (li.tagName !== 'LI' || hidden(li)) continue;
    i++;
    let text = '';
    const nested = [];
    for (const c of li.childNodes) {
      if (c.nodeType === 1 && (c.tagName === 'UL' || c.tagName === 'OL')) nested.push(c);
      else if (c.nodeType === 3) text += ws(c.textContent);
      else if (c.nodeType === 1 && !SKIP.has(c.tagName) && !hidden(c)) {
        if (c.tagName === 'PRE') text += '\n```\n' + c.innerText.replace(/\n$/, '') + '\n```\n';
        else text += ' ' + inline(c) + ' ';
      }
    }
    push('  '.repeat(depth) + (l.tagName === 'OL' ? i + '.' : '-') + ' ' + text.replace(/ {2,}/g, ' ').trim() + '\n');
    nested.forEach(n => list(n, depth + 1));
  }
}
function block(n) {
  const kids = n.shadowRoot ? [...n.shadowRoot.childNodes, ...n.childNodes] : n.childNodes;
  for (const c of kids) {
    if (size > LIMIT) return;
    if (c.nodeType === 3) { buf += ws(c.textContent); continue; }
    if (c.nodeType !== 1 || SKIP.has(c.tagName) || hidden(c)) continue;
    const t = c.tagName;
    if (INLINE.has(t) && !c.shadowRoot) { buf += inline({childNodes: [c]}); continue; }
    flush();
    if (/^H[1-6]$/.test(t)) push('\n' + '#'.repeat(+t[1]) + ' ' + ws(inline(c)).trim() + '\n\n');
    else if (t === 'P' || t === 'DT' || t === 'FIGCAPTION' || t === 'CAPTION') { const x = inline(c).trim(); if (x) push(x + '\n\n'); }
    else if (t === 'PRE') push('```\n' + c.innerText.replace(/\n$/, '') + '\n```\n\n');
    else if (t === 'UL' || t === 'OL') { list(c, 0); push('\n'); }
    else if (t === 'TABLE') table(c);
    else if (t === 'BLOCKQUOTE') { const x = ws(c.innerText).trim(); if (x) push('> ' + x + '\n\n'); }
    else if (t === 'HR') push('\n---\n\n');
    else if (t === 'DETAILS') { const s = c.querySelector(':scope > summary');
      if (s) push('\n**▸ ' + ws(s.innerText).trim() + '**\n\n'); block(c); flush(); }
    else if (t === 'SUMMARY') continue;
    else { block(c); flush(); }
  }
}
block(document.body || document.documentElement);
flush();
let text = out.join('').replace(/\n{3,}/g, '\n\n').trim();
if (size > LIMIT) text += '\n\n[... text truncated at ~2 MB ...]';
return text;
"""

LINKS_JS = r"""
const l = []; const t = document.querySelectorAll('a[href]');
for (let i = 0; i < t.length && i < 3000; i++) l.push({text: (t[i].innerText || t[i].title || '').trim().substring(0, 120), href: t[i].href || ''});
return l;
"""

META_JS = r"""
const m = []; document.querySelectorAll('meta').forEach(t => m.push({name: t.name || t.getAttribute('property') || t.getAttribute('http-equiv') || '', content: (t.content || '').substring(0, 300)}));
return m;
"""

FORMS_JS = r"""
const f = []; document.querySelectorAll('form').forEach(fm => { const fl = [];
  fm.querySelectorAll('input,select,textarea,button').forEach(x => fl.push({tag: x.tagName, type: x.type || '', name: x.name || '', id: x.id || '', placeholder: (x.placeholder || '').substring(0, 60)}));
  f.push({id: fm.id || '', action: fm.action || '', method: fm.method || '', fields: fl}); });
return f;
"""

DOM_JS = r"""
const o = []; const n = document.querySelectorAll('a,button,input,select,textarea,[onclick],[role=button],[role=tab],[role=menuitem],form,h1,h2,h3,nav,header,footer,main,iframe');
for (let i = 0; i < n.length && i < 2000; i++) { const e = n[i]; o.push({tag: e.tagName, id: e.id || '', name: e.name || '', type: e.type || '', role: e.getAttribute('role') || '',
  text: (e.innerText || e.value || '').substring(0, 80), href: e.href || e.src || '', class: (typeof e.className === 'string' ? e.className : '').substring(0, 60)}); }
return o;
"""

STORAGE_JS = r"""
const ls = {}, ss = {};
try { for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); ls[k] = (localStorage.getItem(k) || '').substring(0, 500); } } catch (e) {}
try { for (let j = 0; j < sessionStorage.length; j++) { const q = sessionStorage.key(j); ss[q] = (sessionStorage.getItem(q) || '').substring(0, 500); } } catch (e) {}
return {localStorage: ls, sessionStorage: ss};
"""

PERF_JS = r"""
try { const nav = performance.getEntriesByType('navigation')[0] || {};
  return {ttfb: Math.round(nav.responseStart || 0), domInteractive: Math.round(nav.domInteractive || 0),
          domContentLoaded: Math.round(nav.domContentLoadedEventEnd || 0), loadComplete: Math.round(nav.loadEventEnd || 0),
          resources: performance.getEntriesByType('resource').slice(0, 200).map(r => ({name: r.name.substring(0, 200), type: r.initiatorType, duration: Math.round(r.duration), size: r.transferSize || 0}))};
} catch (e) { return {error: String(e)}; }
"""

CSS_JS = r"""
const s = []; for (let i = 0; i < document.styleSheets.length; i++) { const ss = document.styleSheets[i];
  try { let t = ''; for (const r of ss.cssRules) t += r.cssText + '\n'; s.push({href: ss.href || 'inline', css: t}); }
  catch (e) { s.push({href: ss.href || 'blocked', css: '/* cross-origin: not readable */'}); } }
return s;
"""

SCRIPTS_JS = r"""
const s = []; document.querySelectorAll('script').forEach(t => s.push({src: t.src || 'inline', content: t.innerHTML.substring(0, 80000)}));
return s;
"""

STORAGE_SECRET_WORDS = ("token", "auth", "secret", "msal", "session", "credential", "key", "password", "cookie")
