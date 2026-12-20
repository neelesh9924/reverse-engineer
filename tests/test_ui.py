"""Headless-browser smoke test of the page, over the demo server (dev/demo_server.py) on stand-ins.

It loads the studio in headless Chrome or Edge (dev/cdp.py) and checks what a user would hit
first: the page loads without script errors, a subject shows its findings, the Tools page lists
tools and builds a form, Settings renders, the new-subject dialog opens, closes on Escape and
opens again, Ctrl+K opens the palette, every button has an accessible name, and each view has
exactly one visible h1. Past that first look it opens every finding beside the list, shows the
website subject's screenshot, opens a subject with no findings, checks a dialog returns focus,
jumps to a page from the palette, toggles the theme, runs a tool from the Tools page, asks Claude
(the stand-in) and gets an answer, and checks a 400px-wide window never scrolls sideways.

Then the studio's own look (CLAUDE.md, "The look"): every sticker flat in its tile at every width the layout changes
at; an engine started before your eyes shows in the head and on the bench; the look is drawn (its face, its grounds, its
amber, nothing moving on and on); Tools and Settings share the subject's head, the tools' side held in view. And the
case: What's established beside Still open, from evidence.jsonl and REA's unknowns; Still open with the engine closed;
the confidence ladder's bars and words; What Claude ran matched to findings by tool, arguments and time, never guessed;
Bears on; the bench's states; each tool's reach; the first start; words at AA in both themes; focus shown at every
stop; no holes at 1356, 1536 and 1600 px; the type scale.

Skipped when no Chrome or Edge is found, or when REVERSE_ENGINEER_SKIP_UI=1 (as CI sets).
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
for _path in (REPO, REPO / "dev", REPO / "tests"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import cdp  # noqa: E402  (after the path tweak)
import support  # noqa: E402

# Accessible name of every button, as far as a smoke test can tell: its text, aria-label,
# aria-labelledby's text, or title. Returns the buttons that have none.
UNNAMED_BUTTONS = r"""
(() => {
  const named = (b) => {
    if ((b.textContent || "").trim()) return true;
    if ((b.getAttribute("aria-label") || "").trim()) return true;
    const ids = (b.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean);
    if (ids.some((id) => ((document.getElementById(id) || {}).textContent || "").trim())) return true;
    if ((b.getAttribute("title") || "").trim()) return true;
    return false;
  };
  return [...document.querySelectorAll("button")].filter((b) => !named(b))
    .map((b) => b.outerHTML.slice(0, 160));
})()
"""

# The h1 elements a user can see (rendered, not inside anything hidden).
VISIBLE_H1 = r"""
(() => [...document.querySelectorAll("h1")].filter((el) =>
  el.checkVisibility ? el.checkVisibility() : el.getClientRects().length > 0)
  .map((el) => (el.id || "") + ": " + (el.textContent || "").trim().slice(0, 60)))()
"""

OPEN_DIALOG = "document.querySelector('dialog[open]')"

# ---- the studio's own look (CLAUDE.md, "The look") ----
# Every sticker the page shows sits flat in its tile: wholly inside it with room to spare, not turned, taking no
# pointer, and its tile clear of every control, heading, line of text, chip and other tile. A tile scrolled out of sight
# is passed over. Returns what it found and how many stickers it looked at.
TILES = r"""() => {
  const seen = (el) => {
    for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
      const s = getComputedStyle(n)
      if (s.display === 'none' || s.visibility === 'hidden' || Number(s.opacity) === 0) return false
    }
    const r = el.getBoundingClientRect()
    return r.width > 0 && r.height > 0
  }
  const meets = (a, b) => a.left < b.right - 1 && a.right > b.left + 1 && a.top < b.bottom - 1 && a.bottom > b.top + 1
  const name = (el) => `${el.tagName.toLowerCase()}${el.id ? `#${el.id}` : ''}${el.classList.length ? `.${[...el.classList].slice(0, 2).join('.')}` : ''}`
    + (el.tagName === 'IMG' ? ` (${(el.getAttribute('src') || '').split('/').pop()})` : ` “${(el.innerText || el.getAttribute('aria-label') || '').trim().slice(0, 28)}”`)
  // a box as it shows: clipped by every box from `from` up that clips what it holds (what scrolls it)
  const clipped = (r, from) => {
    r = { left: Math.max(r.left, 0), right: Math.min(r.right, innerWidth), top: Math.max(r.top, 0), bottom: Math.min(r.bottom, innerHeight) }
    for (let n = from; n && n !== document.documentElement; n = n.parentElement) {
      if (getComputedStyle(n).overflow === 'visible') continue
      const c = n.getBoundingClientRect()
      r = { left: Math.max(r.left, c.left), right: Math.min(r.right, c.right), top: Math.max(r.top, c.top), bottom: Math.min(r.bottom, c.bottom) }
    }
    return r
  }
  const found = []
  let looked = 0
  for (const sticker of document.querySelectorAll('img.sticker')) {
    if (!seen(sticker) || sticker.closest('.flying')) continue
    const hero = sticker.closest('.first-art')   // the first start's own picture, on its own as the sample draws it
    const tile = sticker.closest('.tile') || hero
    if (!tile) { found.push(`${name(sticker)} sits in no tile`); continue }
    const t = tile.getBoundingClientRect()
    const shown = clipped(t, tile.parentElement)
    if (shown.right - shown.left < 1 || shown.bottom - shown.top < 1) continue
    looked++
    const s = sticker.getBoundingClientRect()
    if (s.left < t.left - 0.5 || s.top < t.top - 0.5 || s.right > t.right + 0.5 || s.bottom > t.bottom + 0.5) found.push(`${name(sticker)} spills out of its tile`)
    if (!hero && (s.width > t.width - 4 || s.height > t.height - 4)) found.push(`${name(sticker)} fills its tile to the edge`)
    const st = getComputedStyle(sticker)
    if (st.pointerEvents !== 'none') found.push(`${name(sticker)} takes the pointer`)
    if (st.transform !== 'none' && !/^matrix\(1, 0, 0, 1, /.test(st.transform)) found.push(`${name(sticker)} is turned or scaled (${st.transform})`)
    for (const el of document.querySelectorAll('button, a[href], input, select, textarea, h1, h2, h3, p, .chip, .tag, .tile')) {
      if (el === tile || el.contains(tile) || tile.contains(el) || !seen(el)) continue
      if (meets(shown, clipped(el.getBoundingClientRect(), el.parentElement))) found.push(`${name(sticker)}: its tile meets ${name(el)}`)
    }
  }
  return { found, looked }
}"""
# The time-driven motion finished (a sticker at rest, a pop landed); the reader's scroll-driven motion kept.
SETTLE = r"""() => {
  for (const a of document.getAnimations()) {
    const t = a.effect && a.effect.getComputedTiming()
    if (a.timeline === document.timeline && t && t.iterations !== Infinity) a.finish()
  }
}"""
# Everything that scrolls moved on by `by` pixels, or back to its top (0).
SCROLL = r"""(by) => {
  for (const el of [document.scrollingElement, ...document.querySelectorAll('*')]) {
    if (!el || !el.getClientRects().length) continue
    if (by === 0) { if (el.scrollTop) el.scrollTop = 0; continue }
    const s = getComputedStyle(el)
    if ((el === document.scrollingElement || /(auto|scroll)/.test(s.overflowY)) && el.scrollHeight > el.clientHeight + 10) el.scrollTop += by
  }
}"""
# A wide window, the owner's (1536 x 830 at Windows' 125%), a phone, and each side of every width the page's layout
# changes at: 1440 (Ask Claude narrower, the target's size and hash folded), 1299 (the menu a rail), 1180 and 899 (one
# column), with 1600 and 1356 as the owner's other windows.
LOOK_SIZES = ((1920, 1040), (1600, 900), (1536, 830), (1441, 900), (1440, 900), (1356, 830), (1300, 800), (1299, 800),
              (1180, 800), (900, 800), (899, 800), (393, 852))

# ---- the case ----
# Every confidence ladder the page shows: three bars rising, as many lit as REA could go (observed three, derived two,
# inferred one) in its own colour and the rest unlit; and its plain word nearby (seen directly, worked out, likely), in
# the chip, row or step it sits in (as words, or as that row's tooltip and name where the row is narrow), with REA's own
# word on hover there. Returns the ladders it looked at, by REA's word, and what it found.
LADDERS = r"""() => {
  const seen = (el) => el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && el.getClientRects().length > 0
  const colour = (v) => { const t = document.createElement('i'); t.style.color = `var(${v})`; document.body.append(t); const c = getComputedStyle(t).color; t.remove(); return c }
  const LEVELS = { obs: ['observed', 3, colour('--obs'), 'seen directly'], der: ['derived', 2, colour('--der'), 'worked out'],
    inf: ['inferred', 1, colour('--inf'), 'likely'] }
  const off = colour('--line-2')
  const name = (el) => `${el.tagName.toLowerCase()}${el.classList.length ? `.${[...el.classList].slice(0, 2).join('.')}` : ''}`
  const found = [], looked = {}
  for (const l of document.querySelectorAll('.ladder')) {
    if (!seen(l)) continue
    const key = Object.keys(LEVELS).find((k) => l.classList.contains(k))
    const holder = l.closest('.conf, .fchip, .run, .frow-btn, .trail-list li, .tl-run, button, [title]')
    const where = holder ? name(holder) : name(l.parentElement)
    if (!key) { found.push(`a ladder with no level in ${where}`); continue }
    const [word, lit, on, plain] = LEVELS[key]
    looked[word] = (looked[word] || 0) + 1
    const bars = [...l.children].filter((b) => b.tagName === 'B')
    if (bars.length !== 3) { found.push(`${word} ladder in ${where} has ${bars.length} bars`); continue }
    const heights = bars.map((b) => b.getBoundingClientRect().height)
    if (!(heights[0] < heights[1] && heights[1] < heights[2])) found.push(`${word} ladder in ${where}: its bars do not rise (${heights.join(', ')})`)
    const fills = bars.map((b) => getComputedStyle(b).backgroundColor)
    const want = [0, 1, 2].map((i) => (i < lit ? on : off))
    if (fills.join() !== want.join()) found.push(`${word} ladder in ${where}: bars ${fills.join(' / ')}, not ${want.join(' / ')}`)
    if (!holder) { found.push(`${word} ladder alone in ${where}`); continue }
    const said = [holder.innerText, holder.getAttribute('title'), holder.getAttribute('aria-label')].join(' ').toLowerCase()
    if (!said.includes(plain)) found.push(`${word} ladder in ${where} without its plain word ${plain} (“${said.trim().slice(0, 60)}”)`)
    const hover = [holder, ...holder.querySelectorAll('[title]')].map((el) => el.getAttribute('title') || '').join(' ').toLowerCase()
    if (!hover.includes(`rea: ${word}`)) found.push(`${word} ladder in ${where} without REA's word on hover (“${hover.trim().slice(0, 60)}”)`)
  }
  return { looked, found }
}"""
# RE.matchSteps on made-up steps and findings: what each case matched (finding ids, null for none).
MATCH_CASES = r"""(() => {
  const at = (s) => `2026-12-17T10:${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
  const F = (id, tool, args, s, extra = {}) => ({ id, tool, arguments: args, at: at(s), source: 'claude', ...extra })
  const S = (tool, args, s) => ({ tool, arguments: args, at: at(s), text: tool })
  const run = { start: at(0), end: at(300) }
  const ids = (steps, findings, opts = run) => RE.matchSteps(steps, findings, opts).map((e) => (e ? e.id : null))
  const pin = { url: 'https://docs.example.com', cdp_endpoint: 'http://127.0.0.1:9333', target_id: 'T1' }
  return {
    same: ids([S('list_strings', { detail: 'summary' }, 10)], [F('a', 'list_strings', { detail: 'summary' }, 11)]),
    keyOrder: ids([S('read_bytes', { address: '0x10', length: 4 }, 10)], [F('a', 'read_bytes', { length: 4, address: '0x10' }, 11)]),
    otherArgs: ids([S('list_strings', { detail: 'summary' }, 10)], [F('a', 'list_strings', { detail: 'complete' }, 11)]),
    extraArg: ids([S('list_strings', { detail: 'summary' }, 10)], [F('a', 'list_strings', { detail: 'summary', limit: 5 }, 11)]),
    otherTool: ids([S('list_strings', {}, 10)], [F('a', 'search_strings', {}, 11)]),
    before: ids([S('list_strings', {}, 10)], [F('a', 'list_strings', {}, 7)]),
    aMoment: ids([S('list_strings', {}, 10)], [F('a', 'list_strings', {}, 8)]),
    afterTheRun: ids([S('list_strings', {}, 10)], [F('a', 'list_strings', {}, 310)]),
    beforeTheRun: ids([S('list_strings', {}, 10)], [F('a', 'list_strings', {}, 30)], { start: at(40), end: at(300) }),
    byTools: ids([S('list_strings', {}, 10)], [F('a', 'list_strings', {}, 11, { source: 'tools' })]),
    inOrder: ids([S('list_strings', {}, 10), S('list_strings', {}, 20)], [F('b', 'list_strings', {}, 21), F('a', 'list_strings', {}, 11)]),
    oneForTwo: ids([S('list_strings', {}, 10), S('list_strings', {}, 20)], [F('a', 'list_strings', {}, 11)]),
    keptNoArgs: ids([S('list_strings', null, 10)], [F('a', 'list_strings', { detail: 'x'.repeat(5000) }, 11)]),
    noTool: ids([{ text: 'Starting Claude', at: at(1) }], [F('a', 'list_strings', {}, 2)]),
    webPinned: ids([S('capture_page', { url: pin.url }, 10)], [F('a', 'capture_page', pin, 11)], { ...run, web: true }),
    notWebPinned: ids([S('capture_page', { url: pin.url }, 10)], [F('a', 'capture_page', pin, 11)]),
    stillRunning: ids([S('list_strings', {}, 10)], [F('a', 'list_strings', {}, 900)], { start: at(0), end: '' }),
  }
})()"""
# Every word on the page as drawn: its colour over what is behind it (its own and its parents' grounds, a gradient by its
# worst stop, opacity taken in) at 4.5:1, or 3:1 for large words (24 px, or 18.66 px bold). Controls turned off are left
# out, as WCAG leaves them, and so are separators (|, ·), which are marks, not words.
AA = r"""() => {
  const parse = (c) => {
    if (!c) return null
    let m = c.match(/^rgba?\(([^)]+)\)$/)
    if (m) { const p = m[1].split(/[\s,/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1] }
    m = c.match(/^color\(srgb ([^)]+)\)$/)
    if (m) { const p = m[1].split(/[\s/]+/).filter(Boolean).map(Number); return [p[0] * 255, p[1] * 255, p[2] * 255, p.length > 3 ? p[3] : 1] }
    return null
  }
  const over = (top, under) => { const a = top[3]; return [top[0] * a + under[0] * (1 - a), top[1] * a + under[1] * (1 - a), top[2] * a + under[2] * (1 - a), 1] }
  const lum = (c) => { const v = c.slice(0, 3).map((x) => x / 255).map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4)); return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2] }
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05) }
  const stopsOf = (img) => [...img.matchAll(/(rgba?\([^)]+\)|color\(srgb [^)]+\))/g)].map((m) => parse(m[0])).filter(Boolean)
  const grounds = (el) => {
    const layers = []
    for (let n = el; n; n = n.parentElement) {
      const s = getComputedStyle(n)
      if (s.backgroundImage && s.backgroundImage !== 'none' && /gradient/.test(s.backgroundImage)) {
        const stops = stopsOf(s.backgroundImage)
        if (stops.length) { layers.push(stops); if (stops.every((c) => c[3] >= 1)) return layers }
      }
      const bg = parse(s.backgroundColor)
      if (bg && bg[3] > 0) { layers.push([bg]); if (bg[3] >= 1) return layers }
    }
    layers.push([[255, 255, 255, 1]])
    return layers
  }
  const fade = (el) => { let o = 1; for (let n = el; n; n = n.parentElement) o *= Number(getComputedStyle(n).opacity); return o }
  const name = (el) => `${el.tagName.toLowerCase()}${el.id ? `#${el.id}` : ''}${el.classList.length ? `.${[...el.classList].slice(0, 2).join('.')}` : ''}`
  const found = []
  let words = 0
  for (const el of document.querySelectorAll('body *')) {
    if (['SCRIPT', 'STYLE', 'OPTION', 'TITLE', 'NOSCRIPT'].includes(el.tagName) || el.closest('svg')) continue
    const text = [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join('').trim()
    if (!/[\p{L}\p{N}]/u.test(text)) continue
    if (!el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue
    const r = el.getBoundingClientRect()
    if (r.width < 2 || r.height < 2 || r.bottom < 0 || r.top > innerHeight || r.right < 0 || r.left > innerWidth) continue
    if (el.closest('[aria-disabled="true"], :disabled, .sr-only')) continue
    const s = getComputedStyle(el)
    let fg = parse(s.color)
    if (!fg || fg[3] === 0) continue
    fg = [fg[0], fg[1], fg[2], fg[3] * fade(el)]
    const layers = grounds(el)
    let bases = layers[layers.length - 1].map((c) => (c[3] < 1 ? over(c, [255, 255, 255, 1]) : c))
    for (let i = layers.length - 2; i >= 0; i--) bases = layers[i].flatMap((c) => bases.map((b) => over(c, b))).slice(0, 64)
    const size = parseFloat(s.fontSize), bold = Number(s.fontWeight) >= 700
    const need = size >= 24 || (size >= 18.66 && bold) ? 3 : 4.5
    const worst = Math.min(...bases.map((b) => ratio(over(fg, b), b)))
    words++
    if (worst < need - 0.005) found.push(`${name(el)} “${text.slice(0, 40)}” ${worst.toFixed(2)} (needs ${need})`)
  }
  return { words, found: found.slice(0, 40) }
}"""
# The element keyboard focus is on, as a user sees it: whether a ring shows (its outline, its ::after lit in the accent,
# or the ring of the field it sits in), whether it shows at all (in the window, not cut off by what scrolls it), and what
# covers it, if anything does. A ring that fades in is taken as it ends.
FOCUS_STOP = r"""() => {
  for (const a of document.getAnimations()) if (a instanceof CSSTransition) a.finish()
  const el = document.activeElement
  if (!el || el === document.body) return { name: 'body' }
  const name = `${el.tagName.toLowerCase()}${el.id ? `#${el.id}` : ''}${el.classList.length ? `.${[...el.classList].slice(0, 2).join('.')}` : ''} “${(el.getAttribute('aria-label') || el.textContent || el.value || '').trim().slice(0, 30)}”`
  const parse = (c) => { const m = (c || '').match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(/[\s,/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1] }
  const accent = (() => { const t = document.createElement('i'); t.style.color = 'var(--accent)'; document.body.append(t); const c = getComputedStyle(t).color; t.remove(); return c })()
  const s = getComputedStyle(el)
  const outline = s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2 && (parse(s.outlineColor) || [0, 0, 0, 0])[3] > 0
  const after = getComputedStyle(el, '::after').backgroundColor === accent
  let field = false
  for (let n = el.parentElement, i = 0; n && i < 3; n = n.parentElement, i++) {
    const t = getComputedStyle(n)
    if (n.matches(':focus-within') && t.boxShadow !== 'none' && t.borderTopColor === accent) { field = true; break }
  }
  const own = s.boxShadow !== 'none' && s.borderTopColor === accent
  const r = el.getBoundingClientRect()
  let box = { left: r.left, top: r.top, right: r.right, bottom: r.bottom }
  for (let n = el.parentElement; n && n !== document.documentElement; n = n.parentElement) {
    if (getComputedStyle(n).overflow === 'visible') continue
    const c = n.getBoundingClientRect()
    box = { left: Math.max(box.left, c.left), top: Math.max(box.top, c.top), right: Math.min(box.right, c.right), bottom: Math.min(box.bottom, c.bottom) }
  }
  box = { left: Math.max(box.left, 0), top: Math.max(box.top, 0), right: Math.min(box.right, innerWidth), bottom: Math.min(box.bottom, innerHeight) }
  const shows = box.right - box.left >= Math.min(8, r.width) && box.bottom - box.top >= Math.min(8, r.height)
  let covered = ''
  if (shows) {
    const top = document.elementFromPoint((box.left + box.right) / 2, (box.top + box.bottom) / 2)
    if (top && top !== el && !el.contains(top) && !top.contains(el) && !(el.labels && [...el.labels].some((l) => l.contains(top)))) covered = `${top.tagName.toLowerCase()}.${[...top.classList].slice(0, 2).join('.')}`
  }
  return { name, ring: outline || after || field || own, shows, covered }
}"""
# A hole: in a grid of cards (two or more of its items drawn as boxes of their own), a last row that leaves a card's room
# empty. Returns the grids looked at and the holes found.
HOLES = r"""() => {
  const seen = (el) => el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && el.getClientRects().length > 0
  const name = (el) => `${el.tagName.toLowerCase()}${el.id ? `#${el.id}` : ''}${el.classList.length ? `.${[...el.classList].slice(0, 3).join('.')}` : ''}`
  const card = (k) => {
    const t = getComputedStyle(k), r = k.getBoundingClientRect()
    return r.width >= 60 && r.height >= 40 && (t.backgroundColor !== 'rgba(0, 0, 0, 0)' || t.boxShadow !== 'none' || t.backgroundImage !== 'none' || parseFloat(t.borderTopWidth) > 0)
  }
  const boxed = (k) => card(k) || (!!k.firstElementChild && card(k.firstElementChild))   // a card, or a column of cards
  const found = []
  let grids = 0
  for (const g of document.querySelectorAll('body *')) {
    const s = getComputedStyle(g)
    if (!/grid/.test(s.display) || !seen(g)) continue
    const tracks = s.gridTemplateColumns.split(' ').filter((t) => /px$/.test(t)).map(parseFloat)
    if (tracks.length < 2) continue
    const kids = [...g.children].filter((k) => seen(k) && !['absolute', 'fixed'].includes(getComputedStyle(k).position))
    if (kids.length < 2 || kids.filter(boxed).length < 2) continue
    grids++
    const box = g.getBoundingClientRect()
    const left = box.left + parseFloat(s.paddingLeft) + parseFloat(s.borderLeftWidth)
    const right = box.right - parseFloat(s.paddingRight) - parseFloat(s.borderRightWidth)
    const rects = kids.map((k) => k.getBoundingClientRect())
    const lastTop = Math.max(...rects.map((r) => r.top))
    const spans = rects.filter((r) => r.top <= lastTop + 1 && r.bottom > lastTop + 1).map((r) => [r.left, r.right]).sort((a, b) => a[0] - b[0])
    let covered = 0, at = left
    for (const [a, b] of spans) { const from = Math.max(a, at), to = Math.min(b, right); if (to > from) { covered += to - from; at = to } }
    const empty = right - left - covered - (tracks.length - 1) * (parseFloat(s.columnGap) || 0)
    if (empty > Math.max(40, Math.min(...tracks) * 0.75)) found.push(`${name(g)}: ${Math.round(empty)} px empty in its last row (${tracks.length} columns, ${kids.length} items)`)
  }
  return { grids, found }
}"""
# The type scale as drawn: 14 px words, 24 px page titles, no words under 11 px or over 24 px; 36 px buttons and fields
# (a segmented control 36 px with its 30 px parts), 30 px small ones, 24 px extra-small ones and inline copy buttons.
TYPE_SCALE = r"""() => {
  const seen = (el) => el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && el.getClientRects().length > 0
  const name = (el) => `${el.tagName.toLowerCase()}${el.id ? `#${el.id}` : ''}${el.classList.length ? `.${[...el.classList].slice(0, 3).join('.')}` : ''}`
  const out = { body: getComputedStyle(document.body).fontSize, titles: [], off: [] }
  for (const el of document.querySelectorAll('body *')) {
    if (el.closest('svg, .sr-only')) continue
    const text = [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join('').trim()
    if (!text || !seen(el)) continue
    const size = parseFloat(getComputedStyle(el).fontSize)
    if (size < 11 || size > 24) out.off.push(`${name(el)} “${text.slice(0, 24)}” ${size} px words`)
  }
  for (const h1 of document.querySelectorAll('h1')) if (seen(h1)) out.titles.push(getComputedStyle(h1).fontSize)
  for (const b of document.querySelectorAll('.btn')) {
    if (!seen(b)) continue
    const want = b.matches('.xs, .cp') ? 24 : b.matches('.sm, .small, .segmented .btn') ? 30 : 36
    const r = b.getBoundingClientRect()
    if (Math.abs(r.height - want) > 0.5) out.off.push(`${name(b)} “${b.textContent.trim().slice(0, 20)}” ${r.height.toFixed(1)} px tall, not ${want}`)
    else if (b.matches(':not(.xs, .sm, .small, .square, .cp, .segmented .btn)') && getComputedStyle(b).fontSize !== '14px') out.off.push(`${name(b)} “${b.textContent.trim().slice(0, 20)}” words ${getComputedStyle(b).fontSize}`)
  }
  for (const g of document.querySelectorAll('.segmented')) {
    if (seen(g) && Math.abs(g.getBoundingClientRect().height - 36) > 0.5) out.off.push(`${name(g)} ${g.getBoundingClientRect().height.toFixed(1)} px tall, not 36`)
  }
  for (const f of document.querySelectorAll('input.input, select.input')) {
    if (!seen(f)) continue
    const want = f.matches('.sm') ? 30 : 36
    const r = f.getBoundingClientRect()
    if (Math.abs(r.height - want) > 0.5) out.off.push(`${f.id || name(f)} ${r.height.toFixed(1)} px tall, not ${want}`)
  }
  out.off = out.off.slice(0, 30)
  return out
}"""


def _problem_events(events):
    """Script exceptions and console or log errors, as short readable lines."""
    found = []
    for event in events:
        method, params = event.get("method"), event.get("params") or {}
        if method == "Runtime.exceptionThrown":
            details = params.get("exceptionDetails") or {}
            text = (details.get("exception") or {}).get("description") or details.get("text") or "an exception"
            found.append(f"exception: {text.splitlines()[0]} ({details.get('url', '')}:{details.get('lineNumber', '')})")
        elif method == "Runtime.consoleAPICalled" and params.get("type") in ("error", "assert"):
            parts = [str(arg.get("value", arg.get("description", ""))) for arg in params.get("args") or []]
            found.append("console." + params.get("type") + ": " + " ".join(parts)[:300])
        elif method == "Log.entryAdded" and (params.get("entry") or {}).get("level") == "error":
            entry = params["entry"]
            found.append(f"log ({entry.get('source')}): {entry.get('text', '')[:300]} {entry.get('url', '')}")
    return found


def _browser():
    if os.environ.get("REVERSE_ENGINEER_SKIP_UI") == "1":
        return None
    from app import config
    return config.browser_path()


class PageSmokeTest(unittest.TestCase):
    """One demo server and one headless page, shared by the checks below (which run in order)."""

    maxDiff = None   # show every page error, not the first few

    @classmethod
    def setUpClass(cls):
        chrome = _browser()
        if not chrome:
            raise unittest.SkipTest("no Chrome or Edge found (or REVERSE_ENGINEER_SKIP_UI=1)")
        import demo_server

        cls.demo_server = demo_server
        cls.tmp = Path(tempfile.mkdtemp(prefix="reverse-engineer-ui-"))
        cls.httpd = demo_server.build(cls.tmp)
        cls.browser = cdp.Browser(chrome).start()
        try:
            cls.page = cls.browser.page()
            for domain in ("Page", "Runtime", "Log"):
                cls.page.call(f"{domain}.enable")
            base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
            cls.page.navigate(f"{base}/auth?token={demo_server.TOKEN}")
            cls.loaded = cls.page.wait("document.readyState === 'complete' && window.RE && "
                                       "document.querySelectorAll('#list li').length >= 3", timeout=30, after=1.5)
        except Exception:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        browser = getattr(cls, "browser", None)
        if browser is not None:
            browser.close()
        httpd = getattr(cls, "httpd", None)
        if httpd is not None:
            cls.demo_server.stop(httpd)
        if getattr(cls, "tmp", None):
            shutil.rmtree(cls.tmp, ignore_errors=True)

    # ---- helpers ----

    def go(self, hash_):
        self.page.evaluate(f"location.hash = {json.dumps(hash_)}")

    def until(self, condition, what, timeout=20):
        self.assertTrue(self.page.wait(condition, timeout=timeout, after=0.3), f"{what} (waited for: {condition})")

    def escape(self):
        self.page.key("Escape", "Escape", 27)

    def assert_view_is_sound(self, view):
        unnamed = self.page.evaluate(UNNAMED_BUTTONS)
        self.assertEqual(unnamed, [], f"{view}: buttons without an accessible name")
        h1s = self.page.evaluate(VISIBLE_H1)
        self.assertEqual(len(h1s), 1, f"{view}: expected exactly one visible h1, found {h1s}")

    def assert_no_page_errors(self, when):
        self.page.pump(0.5)
        problems = _problem_events(self.page.events)
        self.assertEqual(problems, [], f"script or console errors {when}")

    # ---- the checks ----

    def test_01_loads_without_errors(self):
        self.assertTrue(self.loaded, "the studio did not finish loading with the demo's three subjects")
        self.assert_no_page_errors("on load")

    def test_02_subject_page_shows_findings(self):
        self.go(self.httpd.demo["app"])
        self.until("document.querySelectorAll('#subjectPage:not([hidden]) .frow').length >= 1",
                   "the subject page shows no finding")
        self.assert_view_is_sound("subject page")

    def test_03_tools_page_lists_tools_and_builds_a_form(self):
        self.go("~tools")
        self.until("document.querySelectorAll('#toolsPage:not([hidden]) .tl-tool').length > 0",
                   "the Tools page lists no tools")
        self.page.evaluate("document.querySelector('#toolsPage button[data-name][aria-expanded]').click()")
        self.until("(() => { const b = document.querySelector('#toolsPage button[data-name][aria-expanded=\"true\"]');"
                   " const body = b && document.getElementById(b.getAttribute('aria-controls'));"
                   " return body && !body.hidden && body.querySelector('form'); })()",
                   "opening a tool did not build its form")
        self.assert_view_is_sound("Tools page")

    def test_04_settings_page_renders(self):
        self.go("~settings")
        self.until("(() => { const p = document.getElementById('settingsPage');"
                   " return p && !p.hidden && p.querySelectorAll('h2, h3').length > 0; })()",
                   "the Settings page did not render")
        self.assert_view_is_sound("Settings page")

    def test_05_new_subject_dialog_closes_on_escape_and_reopens(self):
        self.go(self.httpd.demo["app"])
        self.until("!document.getElementById('subjectPage').hidden", "the subject page did not come back")
        self.go("~new")
        self.until(OPEN_DIALOG, "#~new opened no dialog")
        self.assertEqual(self.page.evaluate(UNNAMED_BUTTONS), [], "new-subject dialog: buttons without a name")
        self.escape()
        self.until(f"!{OPEN_DIALOG}", "Escape did not close the new-subject dialog")
        self.go("~new")
        self.until(OPEN_DIALOG, "a second #~new did not open the dialog again")
        self.escape()
        self.until(f"!{OPEN_DIALOG}", "Escape did not close the reopened dialog")

    def test_06_ctrl_k_opens_the_palette(self):
        self.page.evaluate("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
        self.page.key("k", "KeyK", 75, modifiers=2)
        self.until(f"{OPEN_DIALOG} && {OPEN_DIALOG}.querySelector('[role=combobox]')",
                   "Ctrl+K did not open the palette")
        self.assertEqual(self.page.evaluate(UNNAMED_BUTTONS), [], "palette: buttons without a name")
        self.escape()
        self.until(f"!{OPEN_DIALOG}", "Escape did not close the palette")

    def open_finding(self, key, what="the finding"):
        """Opens the finding with this key beside the list (a click on its row) and waits for it to be drawn."""
        row = f"document.querySelector('#subjectPage .frow[data-key={json.dumps(key)}] .frow-btn')"
        self.until(row, f"{what} is not in the list")
        if self.page.evaluate(f"{row}.getAttribute('aria-current') !== 'true'"):
            self.page.evaluate(f"{row}.click()")
        self.until(f"(() => {{ const fd = document.querySelector('#subjectPage .fd'); return !!fd && !fd.hidden && "
                   f"{row}.getAttribute('aria-current') === 'true' && !!fd.querySelector('.fd-body'); }})()",
                   f"{what} did not open beside the list")

    def close_finding(self):
        if self.page.evaluate("(() => { const fd = document.querySelector('#subjectPage .fd'); return !!fd && !fd.hidden; })()"):
            self.page.evaluate("document.querySelector('#subjectPage .fd [data-act=close-finding]').click()")
            self.until("document.querySelector('#subjectPage .fd').hidden", "the open finding did not close")

    def test_07_every_finding_opens_beside_the_list_and_renders(self):
        self.go(self.httpd.demo["app"])
        self.until("document.querySelectorAll('#subjectPage:not([hidden]) .frow').length >= 5",
                   "the subject page lost its findings")
        keys = self.page.evaluate("[...document.querySelectorAll('#subjectPage .frow')].map((li) => li.dataset.key)")
        empty = []
        for key in keys:
            self.open_finding(key)
            drawn = self.page.evaluate("(() => { const b = document.querySelector('#subjectPage .fd .fd-body');"
                                       " return b.textContent.trim().length > 0 && b.getClientRects().length > 0; })()")
            if not drawn:
                empty.append(key)
        self.assertEqual(empty, [], "findings that open with nothing drawn")
        self.assert_view_is_sound("subject page with a finding open")
        # Esc closes it, and focus goes back to its row
        self.page.evaluate("document.getElementById('fdTitle').focus()")
        self.escape()
        self.until(f"document.querySelector('#subjectPage .fd').hidden && document.activeElement === "
                   f"document.querySelector('#subjectPage .frow[data-key={json.dumps(keys[-1])}] .frow-btn')",
                   "Esc did not close the finding and give focus back to its row")
        self.assert_no_page_errors("after opening every finding")

    def test_08_website_subject_shows_its_screenshot(self):
        self.go(self.httpd.demo["website"])
        self.until("document.querySelectorAll('#subjectPage:not([hidden]) .frow').length >= 2",
                   "the website subject shows no finding")
        loaded = "[...document.querySelectorAll('#subjectPage .fd .ev-img')].some((img) => img.complete && img.naturalWidth > 0)"
        for key in self.page.evaluate("[...document.querySelectorAll('#subjectPage .frow')].map((li) => li.dataset.key)"):
            self.open_finding(key)
            if self.page.wait(loaded, timeout=3, after=0.2):
                break
        self.until(loaded, "the captured screenshot did not render as an image")
        self.assert_view_is_sound("website subject page")
        self.close_finding()

    def test_09_subject_without_findings_renders(self):
        self.go(self.httpd.demo["tool"])
        self.until("(() => { const t = document.getElementById('title');"
                   " return !document.getElementById('subjectPage').hidden && t && /Sync helper/.test(t.textContent); })()",
                   "the subject without findings did not open")
        self.until("document.querySelector('#panels').textContent.trim().length > 0", "its panels are empty")
        self.assert_view_is_sound("subject page without findings")
        self.assert_no_page_errors("on a subject without findings")

    def test_10_subject_settings_dialog_returns_focus(self):
        self.go(self.httpd.demo["app"])
        self.until("!document.getElementById('subjectPage').hidden && !document.getElementById('subjectSettings').hidden",
                   "the subject settings button is not shown")
        self.page.evaluate("document.getElementById('subjectSettings').focus();"
                           "document.getElementById('subjectSettings').click()")
        self.until(f"{OPEN_DIALOG} && {OPEN_DIALOG}.contains(document.activeElement)",
                   "subject settings opened no dialog with focus inside")
        self.assertEqual(self.page.evaluate(UNNAMED_BUTTONS), [], "subject settings: buttons without a name")
        self.escape()
        self.until(f"!{OPEN_DIALOG} && document.activeElement && document.activeElement.id === 'subjectSettings'",
                   "closing the dialog did not return focus to its opener")

    def test_11_palette_search_navigates(self):
        self.page.key("k", "KeyK", 75, modifiers=2)
        self.until(f"{OPEN_DIALOG} && {OPEN_DIALOG}.querySelector('[role=combobox]')", "Ctrl+K did not open the palette")
        self.page.call("Input.insertText", {"text": "Settings"})
        self.until(f"{OPEN_DIALOG}.querySelectorAll('[role=option]').length > 0", "the palette found nothing for Settings")
        self.page.key("Enter", "Enter", 13)
        self.until(f"!{OPEN_DIALOG} && location.hash === '#~settings' && !document.getElementById('settingsPage').hidden",
                   "choosing Settings in the palette did not open Settings")

    def test_12_theme_toggle_switches_and_stays_in_sync(self):
        before = self.page.evaluate("document.documentElement.dataset.theme || ''")
        self.page.evaluate("document.getElementById('themeBtn').click()")
        self.until(f"(document.documentElement.dataset.theme || '') !== {json.dumps(before)}",
                   "the theme toggle did not change the theme")
        label = self.page.evaluate("document.getElementById('themeBtn').getAttribute('aria-label')")
        now = self.page.evaluate("document.documentElement.dataset.theme")
        self.assertNotIn(now, label.lower(), "the theme toggle should name the theme it switches to")
        self.page.evaluate("document.getElementById('themeBtn').click()")
        self.until(f"(document.documentElement.dataset.theme || '') === {json.dumps(before)}",
                   "the theme toggle did not switch back")

    def test_13_tools_page_runs_a_tool(self):
        self.go(self.httpd.demo["app"])
        self.until("!document.getElementById('subjectPage').hidden", "the subject page did not open")
        self.go("~tools/binary_overview")
        self.until("(() => { const b = document.querySelector('#toolsPage button[aria-label=\"Run Binary Overview\"]');"
                   " return b && b.getClientRects().length > 0; })()", "#~tools/binary_overview did not open the tool")
        self.page.evaluate("document.querySelector('#toolsPage button[aria-label=\"Run Binary Overview\"]').click()")
        self.until("(() => { const s = document.querySelector('#toolsPage .tl-run .tl-run-status');"
                   " return s && !s.classList.contains('running'); })()", "the run never finished", timeout=40)
        status = self.page.evaluate("document.querySelector('#toolsPage .tl-run .tl-run-status').textContent")
        self.assertEqual(status.strip(), "Done", "running Binary Overview on the stand-in did not succeed")
        self.until("document.querySelector('#toolsPage .tl-run .tl-run-body').textContent.trim().length > 0",
                   "the run's result is empty")
        when = self.page.evaluate("document.querySelector('#toolsPage .tl-run time').textContent")
        self.assertRegex(when.strip(), r"^\d\d:\d\d$", "a run's time is not the studio's 24-hour clock")
        self.assert_view_is_sound("Tools page after a run")

    def test_14_asking_claude_gets_an_answer(self):
        self.go(self.httpd.demo["app"])
        self.until("!document.getElementById('subjectPage').hidden",
                   "the subject page with the Ask panel did not open")
        count = self.page.evaluate("document.querySelectorAll('#messages > *').length")
        self.page.evaluate("const t = document.getElementById('askText'); t.focus(); t.value = 'What is this?';"
                           "t.dispatchEvent(new Event('input', {bubbles: true}));"
                           "document.getElementById('sendBtn').click()")
        self.until(f"document.querySelectorAll('#messages > *').length >= {count + 2} && "
                   "/Done\\./.test(document.getElementById('messages').lastElementChild.textContent)",
                   "Claude's answer did not appear", timeout=60)
        self.assert_view_is_sound("subject page after an answer")

    def test_15_narrow_window_has_no_sideways_scroll(self):
        self.page.call("Emulation.setDeviceMetricsOverride",
                       {"width": 400, "height": 800, "deviceScaleFactor": 1, "mobile": False})
        try:
            for view in (self.httpd.demo["app"], "~tools", "~settings"):
                self.go(view)
                self.page.pump(1.0)
                wide = self.page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                self.assertLessEqual(wide, 1, f"{view}: the page scrolls sideways at 400px")
        finally:
            self.page.call("Emulation.clearDeviceMetricsOverride")

    # ---- keyboard focus, ranking and errors (each of these once lost focus or misled) ----

    def enter(self):
        self.page.key("Enter", "Enter", 13, text="\r")

    def active(self):
        return self.page.evaluate("(() => { const a = document.activeElement; return a ? "
                                  "(a.getAttribute('aria-label') || a.id || a.tagName) : ''; })()")

    def show_all(self, on=True):
        """The Tools page listing every tool (on) or only those that fit the subject (off), by its own switch."""
        self.go("~tools")
        self.until("!document.getElementById('toolsPage').hidden && document.getElementById('tlAll')", "the Tools page did not open")
        if self.page.evaluate("!document.getElementById('tlAll').hidden && "
                              f"document.getElementById('tlAll').getAttribute('aria-pressed') !== {json.dumps(str(on).lower())}"):
            self.page.evaluate("document.getElementById('tlAll').click()")
        self.until(f"document.getElementById('tlAll').hidden || document.getElementById('tlAll').getAttribute('aria-pressed') === {json.dumps(str(on).lower())}",
                   "the Show all switch did not turn")

    def tools_on(self, slug):
        """The Tools page with this subject chosen in Runs on."""
        self.go("~tools")
        self.until("!document.getElementById('toolsPage').hidden && document.getElementById('tlSubject')", "the Tools page did not open")
        self.page.evaluate(f"{{ const p = document.getElementById('tlSubject'); p.value = {json.dumps(slug)}; p.dispatchEvent(new Event('change')); }}")
        self.until(f"document.getElementById('tlSubject').value === {json.dumps(slug)}", "the subject was not chosen")

    def test_16_tools_search_opens_the_best_match(self):
        self.show_all(True)   # Decompile All fits a program, not the demo's APK: the whole list is searched here
        self.until("!document.getElementById('toolsPage').hidden && document.getElementById('tlSearch')",
                   "the Tools page did not open")
        self.page.evaluate("{ const s = document.getElementById('tlSearch'); s.focus(); s.value = 'decompile all';"
                           "s.dispatchEvent(new Event('input', {bubbles: true})); }")
        first = self.page.evaluate("[...document.querySelectorAll('#tlList .tl-toggle')]"
                                   ".find((b) => b.offsetParent !== null).dataset.name")
        self.assertEqual(first, "decompile_all", "the exact title match is not listed first")
        self.enter()
        self.until("location.hash === '#~tools/decompile_all'", "Enter in the search did not open Decompile All")
        self.clear_search()

    def clear_search(self):
        self.page.evaluate("{ const s = document.getElementById('tlSearch'); s.value = '';"
                           "s.dispatchEvent(new Event('input', {bubbles: true})); }")

    def test_17_cancelling_a_run_keeps_focus_in_the_form(self):
        self.go(self.httpd.demo["app"])
        self.until("!document.getElementById('subjectPage').hidden", "the subject page did not open")
        self.go("~tools/decompile_all")
        run = "document.querySelector('#toolsPage button[aria-label=\"Run Decompile All\"]')"
        cancel = "document.querySelector('#toolsPage button[aria-label=\"Cancel Decompile All\"]')"
        self.until(f"{run} && {run}.getClientRects().length > 0 && "
                   "document.querySelector('#tool-decompile_all-body input').value", "the tool did not open prefilled")
        self.page.evaluate(f"{run}.focus()")
        self.enter()
        self.until(f"document.activeElement === {cancel}", "Run did not hand focus to Cancel")
        self.page.pump(0.5)
        self.enter()
        self.page.pump(0.1)
        self.assertIn(self.active(), ("Cancel Decompile All", "Run Decompile All"), "pressing Cancel dropped focus")
        self.until("(() => { const s = document.querySelector('#tool-decompile_all-body .tl-run .tl-run-status');"
                   " return s && !s.classList.contains('running'); })()", "the cancelled run never ended", timeout=30)
        self.until(f"document.activeElement === {run}", "focus did not come back to Run after the cancel")

    def test_18_unstarring_in_favourites_keeps_focus(self):
        self.show_all(True)   # Binary Overview and List Strings fit a program, not the demo's APK
        self.until("!document.getElementById('toolsPage').hidden", "the Tools page did not open")
        self.clear_search()
        for title in ("Binary Overview", "List Strings"):
            self.page.evaluate(f"document.querySelector('#toolsPage button[aria-label=\"Favourite: {title}\"]').click()")
        self.page.evaluate("document.querySelector('#toolsPage .tl-cat[data-view=\"fav\"]').click()")
        self.until("[...document.querySelectorAll('#tlList .tl-tool')].filter((e) => !e.hidden).length === 2",
                   "Favourites does not show the two starred tools")
        self.page.evaluate("document.querySelector('#toolsPage button[aria-label=\"Favourite: Binary Overview\"]').focus()")
        self.enter()
        self.page.pump(0.3)
        self.assertEqual(self.active(), "Favourite: List Strings", "un-starring dropped focus")
        self.enter()
        self.page.pump(0.3)
        self.assertNotIn(self.active(), ("BODY", "title", ""), "un-starring the last favourite dropped focus")
        self.page.evaluate("document.querySelector('#toolsPage .tl-cat[data-view=\"all\"]').click()")

    def test_19_declining_a_state_changing_tool_runs_nothing(self):
        self.go("~tools/export_evidence_bundle")
        run = "document.querySelector('#toolsPage button[aria-label=\"Run Export Evidence Bundle\"]')"
        self.until(f"{run} && {run}.getClientRects().length > 0 && "
                   "document.querySelector('#tool-export_evidence_bundle-body input').value",
                   "the tool did not open prefilled")
        self.page.evaluate("RE.store.set('tools.recent', [])")
        self.page.evaluate(f"{run}.click()")
        self.until(OPEN_DIALOG, "a state-changing tool ran without asking")
        message = self.page.evaluate(f"{OPEN_DIALOG}.textContent")
        self.assertEqual(message.count("change state"), 1, "the question says the same thing twice")
        listed = ("[document.querySelectorAll('#tool-export_evidence_bundle-body .tl-run').length,"
                  " [...document.querySelectorAll('#tlRuns:not([hidden]) .run .run-text b')].filter((b) => b.textContent === 'Export Evidence Bundle').length]")
        self.assertEqual(self.page.evaluate(listed), [0, 0], "the run showed as running behind the question")
        self.escape()
        self.until(f"!{OPEN_DIALOG}", "Escape did not close the question")
        self.page.pump(0.3)
        self.assertEqual(self.page.evaluate(listed), [0, 0])
        self.assertNotIn("export_evidence_bundle", self.page.evaluate("RE.store.get('tools.recent', [])"),
                         "a tool that never ran went into Recent")

    def test_20_new_subject_dialog_leaves_no_dead_history(self):
        self.go("~tools")
        self.until("!document.getElementById('toolsPage').hidden", "the Tools page did not open")
        self.go(self.httpd.demo["app"])
        self.until("!document.getElementById('subjectPage').hidden", "the subject page did not open")
        for _ in range(2):
            self.go("~new")
            self.until(OPEN_DIALOG, "#~new opened no dialog")
            self.escape()
            self.until(f"!{OPEN_DIALOG} && location.hash === {json.dumps('#' + self.httpd.demo['app'])}",
                       "closing the dialog did not come back to the subject")
        self.page.evaluate("history.back()")
        self.until("location.hash === '#~tools'", "Back was spent on a copy of the subject page")

    def test_21_a_server_error_in_new_subject_marks_the_path(self):
        self.go("~new")
        self.until(OPEN_DIALOG, "#~new opened no dialog")
        self.page.evaluate("{ const p = document.getElementById('ns-path'); p.focus();"
                           f"p.value = {json.dumps(str(self.tmp / 'nothing-here.exe'))};"
                           "p.dispatchEvent(new Event('input', {bubbles: true}));"
                           f"{OPEN_DIALOG}.querySelector('button[type=submit]').click(); }}")
        self.until("document.getElementById('ns-path').getAttribute('aria-invalid') === 'true'",
                   "the server's path error was not put on the path field")
        described = self.page.evaluate("document.getElementById('ns-path').getAttribute('aria-describedby')")
        self.assertIn("ns-path-err", described)
        self.assertIn("no file", self.page.evaluate("document.getElementById('ns-path-err').textContent"))
        self.assertTrue(self.page.evaluate(f"{OPEN_DIALOG}.querySelector('.form-error').hidden"))
        self.escape()
        self.until(f"!{OPEN_DIALOG}", "Escape did not close the dialog")

    def test_22_a_backend_path_error_marks_its_field(self):
        self.go("~settings")
        self.until("document.querySelector('#settingsPage [data-path]')", "Settings shows no backend path")
        field = self.page.evaluate("document.querySelector('#settingsPage [data-path]').id")
        self.page.evaluate(f"{{ const p = document.getElementById({json.dumps(field)});"
                           f"p.value = {json.dumps(str(self.tmp / 'no-such-backend'))};"
                           "[...document.querySelectorAll('#settingsPage button')]"
                           ".find((b) => b.textContent.trim() === 'Save backends').click(); }")
        self.until(f"document.getElementById({json.dumps(field)}).getAttribute('aria-invalid') === 'true' && "
                   f"document.activeElement === document.getElementById({json.dumps(field)})",
                   "the backend's path error was not put on its field")
        self.page.evaluate(f"{{ const p = document.getElementById({json.dumps(field)}); p.value = '';"
                           "p.dispatchEvent(new Event('input', {bubbles: true})); }")

    def test_23_settings_and_the_shell_share_one_checklist(self):
        self.go("~settings")
        self.until("document.querySelectorAll('#settingsPage .setup-row').length > 0", "Settings shows no checklist")
        rows = self.page.evaluate("document.querySelectorAll('#settingsPage .setup-row').length")
        items = self.page.evaluate("RE.setupItems(RE.state.checks, RE.state.setup, RE.state.catalog).length")
        self.assertEqual(rows, items)
        self.assertIn("notice", self.page.evaluate("RE.setupItems(RE.state.checks, RE.state.setup).map((i) => i.id)"))

    def test_24_analysis_settings_are_named_and_set_on_enter(self):
        """REA's analysis settings sit in the subject's settings (the gear in its head): each Keep box says which setting
        it keeps, and Enter in a value sets it."""
        self.go(self.httpd.demo["app"])
        self.until("!document.getElementById('subjectPage').hidden && !document.getElementById('subjectSettings').hidden",
                   "the subject settings button is not shown")
        self.page.evaluate("document.getElementById('subjectSettings').click()")
        self.until(f"{OPEN_DIALOG} && {OPEN_DIALOG}.querySelector('.pn-settings')", "the subject's settings hold no Analysis settings")
        self.until(f"{OPEN_DIALOG}.querySelector('input[data-act=keep]')", "no analysis setting was listed", timeout=30)
        names = self.page.evaluate(f"[...{OPEN_DIALOG}.querySelectorAll('.pn-setting')].map((li) => "
                                   "[li.dataset.key, li.querySelector('label.pn-check').textContent])")
        self.assertTrue(names, "no analysis setting was listed")
        for key, label in names:
            self.assertIn(key, label, "a Keep checkbox does not say which setting it keeps")
        self.page.evaluate(f"{{ const i = {OPEN_DIALOG}.querySelector('input[data-act=value]'); i.focus(); i.value = '120'; }}")
        self.enter()
        self.until("/ set\\./.test(document.getElementById('live').textContent) || "
                   f"!!{OPEN_DIALOG}.querySelector('.field-error:not([hidden])')",
                   "Enter in an analysis setting did nothing")
        self.page.evaluate("document.activeElement.blur()")
        self.escape()
        self.until(f"!{OPEN_DIALOG}", "Escape did not close the subject's settings")

    def test_25_a_dropped_file_goes_with_the_question(self):
        self.go(self.httpd.demo["app"])
        self.until("!document.getElementById('subjectPage').hidden && !document.getElementById('attachBtn').hidden",
                   "the Ask panel has no paperclip")
        self.until("!(RE.state.job && RE.state.job.status === 'running')", "an earlier run did not end", timeout=60)
        count = self.page.evaluate("document.querySelectorAll('#messages > *').length")
        # Dropped on the Ask panel, as from Explorer: a chip in the composer.
        self.page.evaluate("{ const dt = new DataTransfer();"
                           "dt.items.add(new File(['started\\nfailed at 0x401000\\n'], 'run.log', { type: 'text/plain' }));"
                           "document.getElementById('assist').dispatchEvent(new DragEvent('drop', "
                           "{ dataTransfer: dt, bubbles: true, cancelable: true })); }")
        self.until("document.querySelectorAll('#askFiles .att-chip').length === 1 && "
                   "!!document.querySelector('#askFiles .att-remove[aria-label=\"Remove run.log\"]')",
                   "the dropped file has no chip in the composer")
        self.page.evaluate("{ const box = document.getElementById('askText'); box.focus(); box.value = 'Where did it fail?';"
                           "box.dispatchEvent(new Event('input', {bubbles: true}));"
                           "document.getElementById('sendBtn').click(); }")
        self.until(f"document.querySelectorAll('#messages > *').length >= {count + 2} && "
                   "/Done\\./.test(document.getElementById('messages').lastElementChild.textContent)",
                   "Claude's answer did not appear", timeout=60)
        self.assertEqual(self.page.evaluate("document.querySelectorAll('#askFiles .att-chip').length"), 0,
                         "the sent file stayed in the composer")
        # On the sent question: a chip that downloads the file, served back sandboxed.
        sent = self.page.evaluate("(async () => { const a = [...document.querySelectorAll('#messages .msg.user "
                                  ".msg-files a.att-chip')].pop(); if (!a) return null; const r = await fetch(a.href);"
                                  "return [a.getAttribute('download'), a.getAttribute('aria-label'), r.status,"
                                  "r.headers.get('content-disposition'), r.headers.get('content-security-policy'),"
                                  "await r.text()]; })()")
        self.assertIsNotNone(sent, "the sent question shows no chip for its file")
        download, label, status, disposition, policy, text = sent
        self.assertEqual((download, status, text), ("run.log", 200, "started\nfailed at 0x401000\n"))
        self.assertIn("Download run.log", label)
        self.assertTrue(disposition.startswith("attachment;") and policy.startswith("sandbox"), (disposition, policy))
        self.assert_view_is_sound("subject page after sending a file")

    def test_26_what_the_studio_found_is_in_its_box_and_found_again(self):
        """What the studio finds by itself (the owner's word, 18 Nov 2026), as their other studios show it: the whole path
        in the box, Found by itself beside the name, and Find it once the box is emptied. Left as found, it is saved
        empty: it stays the studio's to find. A path of the user's own shows no chip."""
        kept = self.tmp / "data" / "settings.json"
        saved = lambda: json.loads(kept.read_text(encoding="utf-8"))  # noqa: E731
        self.go(self.httpd.demo["app"])
        self.go("~settings")
        # a backend's box holds what was found for it as soon as its row is drawn (here: the browser these checks run in)
        self.until("!!document.querySelector('#settingsPage [data-path=\"chrome\"]')", "Settings shows no browser backend")
        first = self.page.evaluate("[document.querySelector('#settingsPage [data-path=\"chrome\"]').value,"
                                   " (RE.state.checks.backends.find((b) => b.id === 'chrome') || {}).found_path || '']")
        self.assertTrue(first[1], "the browser these checks run in was not found")
        self.assertEqual(first[0], first[1], "the browser backend's box did not hold its found path when Settings opened")
        box, chip, find = ("document.getElementById('set-in-claude_bin')", "document.querySelector('[data-found=\"claude\"]')",
                           "document.querySelector('[data-find=\"claude\"]')")
        found = "(RE.state.checks.claude && RE.state.checks.claude.found && RE.state.checks.claude.path)"
        seen = "((el) => !!el && !el.hidden && el.getClientRects().length > 0)"
        # Claude Code (the demo's stand-in): the path its check found, in the box, with the chip and no Find it
        self.until(f"(() => {{ const b = {box}, c = {chip}; return !!b && !!b.value && b.value === {found} && {seen}(c)"
                   f" && c.textContent === 'Found by itself' && c.classList.contains('ok') && {find}.hidden; }})()",
                   "Claude Code's box does not hold the path it found, with Found by itself beside its name")
        # emptied: the chip goes and Find it comes; Find it looks again, puts the path back and leaves focus in the box
        self.page.evaluate(f"{{ const b = {box}; b.focus(); b.value = ''; b.dispatchEvent(new Event('input', {{bubbles: true}})); }}")
        self.until(f"{seen}({find}) && {chip}.hidden", "an emptied box offers no Find it, or keeps its chip")
        self.assertEqual(self.page.evaluate(f"{find}.getAttribute('aria-label')"), "Find it: Claude Code")
        self.page.evaluate(f"{{ const f = {find}; f.focus(); f.click(); }}")
        self.until(f"(() => {{ const b = {box}; return b.value === {found} && {seen}({chip}) && {find}.hidden"
                   " && document.activeElement === b; })()", "Find it did not put the found path back in the box", timeout=60)
        # left as found, it is saved empty (the stand-in's command is no program the server would take as a path)
        self.page.evaluate("document.querySelector('#set-claude button[type=submit]').click()")
        self.until(f"[...document.querySelectorAll('#set-claude .result')].some((n) => n.textContent.trim() === 'Saved.')"
                   f" || {box}.getAttribute('aria-invalid') === 'true'", "saving Claude's settings said nothing")
        self.assertIsNone(self.page.evaluate(f"{box}.getAttribute('aria-invalid')"),
                          self.page.evaluate("document.getElementById('set-claude').textContent"))
        self.assertEqual(saved().get("claude_bin", ""), "")
        self.until(f"{seen}({chip}) && {box}.value === {found}", "after saving, the box no longer shows what was found")
        # a path of the user's own: kept as given, with no chip, when Settings is opened again and the checks are drawn
        own = sys.executable
        self.page.evaluate(f"{{ const b = {box}; b.value = {json.dumps(own)}; b.dispatchEvent(new Event('input', {{bubbles: true}}));"
                           " document.querySelector('#set-claude button[type=submit]').click(); }")
        for _ in range(100):
            if saved().get("claude_bin") == own:
                break
            self.page.pump(0.2)
        self.assertEqual(saved().get("claude_bin"), own)
        self.until("document.querySelector('#set-claude button[type=submit]').getAttribute('aria-disabled') !== 'true'",
                   "the save did not finish")
        self.go(self.httpd.demo["app"])
        self.until("document.getElementById('settingsPage').hidden", "Settings did not close")
        self.go("~settings")
        self.until(f"(() => {{ const b = {box}; return !!b && b.value === {json.dumps(own)} && !!{found} && {chip}.hidden"
                   f" && {find}.hidden; }})()", "a path of the user's own was replaced, or shows a chip or Find it")
        # emptied, Find it sets the user's path aside and finds the studio's again
        self.page.evaluate(f"{{ const b = {box}; b.value = ''; b.dispatchEvent(new Event('input', {{bubbles: true}}));"
                           f" const f = {find}; f.focus(); f.click(); }}")
        self.until(f"(() => {{ const b = {box}; return b.value === {found} && {seen}({chip}) && {find}.hidden; }})()",
                   "Find it did not set the user's own path aside and find the studio's again", timeout=60)
        self.assertEqual(saved().get("claude_bin", ""), "")
        # the REA folder the demo names itself: the user's own, so no chip and no Find it
        rea = self.page.evaluate("[document.getElementById('set-in-rea_dir').value, document.querySelector('[data-found=\"rea\"]').hidden,"
                                 " document.querySelector('[data-find=\"rea\"]').hidden]")
        self.assertEqual(rea, [saved()["rea_dir"], True, True])
        # Node and the backends, as this PC's checks found them: each found path in its box with the chip, else Not found
        self.until("RE.state.checks && !RE.state.checks.checking && Array.isArray(RE.state.checks.backends)", "the checks did not settle", timeout=60)
        rows = self.page.evaluate(
            "(() => { const c = RE.state.checks, out = [];"
            " const add = (name, path, own) => { const chip = document.querySelector(`[data-found=\"${name}\"]`);"
            "   const input = chip.closest('.field').querySelector('input');"
            "   out.push([name, path, own, input.value, chip.hidden ? '' : chip.textContent, input.dataset.found || '']); };"
            " add('node', c.node && c.node.found ? c.node.path || '' : '', '');"
            " for (const b of c.backends) if (b.configurable) add(`bk-${b.id}`, b.found_path || '', b.path || '');"
            " return out; })()")
        self.assertTrue(any(name == "bk-chrome" and path for name, path, *_ in rows), "the browser these checks run in was not found")
        for name, path, own_path, value, chip_text, marked in rows:
            if own_path:
                continue
            if path:
                self.assertEqual((value, chip_text, marked), (path, "Found by itself", path), name)
            else:
                self.assertEqual((value, chip_text), ("", "Not found"), name)
        # Save backends with them as found: none is saved as the user's own path
        self.page.evaluate("[...document.querySelectorAll('#settingsPage button')].find((b) => b.textContent.trim() === 'Save backends').click()")
        self.until("!!document.querySelector('#set-backends .results .result')", "saving the backends said nothing")
        self.assertTrue(self.page.evaluate("!!document.querySelector('#set-backends .results .result.ok')"),
                        self.page.evaluate("document.querySelector('#set-backends .results').textContent"))
        found_paths = {name[3:]: path for name, path, *_ in rows if name.startswith("bk-")}
        for key, entry in saved().get("backends", {}).items():
            self.assertFalse(entry.get("path") and entry.get("path") == found_paths.get(key), f"{key}: its found path was saved as the user's own")
        self.assert_view_is_sound("Settings page with found paths")

    # ---- the studio's own look (CLAUDE.md, "The look") ----

    def size(self, width, height):
        self.page.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})

    def settled(self):
        self.page.evaluate(f"({SCROLL})(0)")
        self.page.pump(0.3)
        self.page.evaluate(f"({SETTLE})()")
        self.page.pump(0.2)

    def test_27_every_sticker_sits_flat_in_its_tile_at_every_width(self):
        """The stickers sit in tiles (the bands and their edges are gone): each wholly inside its tile with room to spare,
        flat, taking no pointer, its tile clear of everything else, at every width the layout changes at, as the page is
        and with what scrolls moved on a little."""
        kept, looked = [], 0
        try:
            for width, height in LOOK_SIZES:
                self.size(width, height)
                for view in (self.httpd.demo["app"], self.httpd.demo["website"], "~tools", "~settings"):
                    self.go(view)
                    self.page.pump(1.0)
                    for by in (0, 140):
                        if by:
                            self.page.evaluate(f"({SCROLL})({by})")
                            self.page.pump(0.3)
                        else:
                            self.settled()
                        seen = self.page.evaluate(f"({TILES})()")
                        kept += [f"{width} {view}{' scrolled' if by else ''}: {f}" for f in seen["found"]]
                        looked += seen["looked"]
                    self.page.evaluate(f"({SCROLL})(0)")
            # the New subject dialog's kinds, each in its tile
            self.size(1536, 830)
            self.go("~new")
            self.until(OPEN_DIALOG, "#~new opened no dialog")
            self.page.pump(0.5)
            seen = self.page.evaluate(f"({TILES})()")
            kept += [f"New subject: {f}" for f in seen["found"]]
            looked += seen["looked"]
            self.escape()
            self.until(f"!{OPEN_DIALOG}", "Escape did not close the New subject dialog")
        finally:
            self.size(self.browser.width, self.browser.height)
        self.assertEqual(kept, [])
        self.assertGreaterEqual(looked, 300, "too few stickers were looked at for the check to mean anything")

    def test_28_an_engine_started_before_your_eyes_shows_in_the_head_and_on_the_bench(self):
        """Starting a subject's engine shows at once where the eye is: the head says Engine running and the bench's REA
        lights up. The head's tile keeps the subject's kind (nothing flies to it any more)."""
        tile = "((document.querySelector('#top .head-tile img') || {}).src || '').split('/static/')[1]"
        chips = "[...document.querySelectorAll('#status .chip')].map((c) => c.textContent).join(' | ')"
        rea = "document.querySelector('#bench .inst-rea')"
        self.go(self.httpd.demo["tool"])
        self.until(f"!document.getElementById('engineBtn').hidden && {rea} && {tile}", "the subject's head and bench")
        if self.page.evaluate(f"/Engine running/.test({chips})"):   # its engine was left running: closed first
            self.page.evaluate("document.getElementById('engineBtn').click()")
            self.until(f"/Engine stopped/.test({chips}) && {rea}.classList.contains('off')", "the engine closed", timeout=30)
        before = self.page.evaluate(f"[{tile}, {chips}, {rea}.className]")
        self.page.evaluate("(() => { window.__flew = []; new MutationObserver(() => { if (document.querySelector('.flying')) "
                           "window.__flew.push(1); }).observe(document.body, { childList: true, subtree: true }); })()")
        self.page.evaluate("document.getElementById('engineBtn').click()")
        self.until(f"/Engine running/.test({chips}) && {rea}.classList.contains('on')",
                   "the head and the bench do not say the engine runs", timeout=30)
        self.page.pump(0.5)
        after = self.page.evaluate(f"[{tile}, document.getElementById('engineBtn').textContent.trim(), window.__flew.length]")
        self.assertEqual(before[0], "art/subject.webp")
        self.assertIn("Engine stopped", before[1])
        self.assertIn("off", before[2].split())
        self.assertEqual(after, ["art/subject.webp", "Close engine", 0])

    def test_29_the_studios_own_look_is_drawn(self):
        """Its own look, as the owner approved it on 17 Dec 2026: its stylesheets only (the shared brand.css is kept but
        not loaded), Plus Jakarta Sans, the cool grey ground and the lighter stage, the amber of the chosen subject and the
        primary button, the kinds' stickers in the menu, and nothing moving on and on; and the amber of the light theme
        turned up in the dark."""
        was = self.page.evaluate("window.studioTheme.get()")
        look = """(() => {
          const cs = (sel, prop) => { const el = document.querySelector(sel); return el ? getComputedStyle(el)[prop] : null; };
          return {
            studio: document.documentElement.dataset.studio,
            sheets: [...document.styleSheets].map((s) => (s.href || 'inline').split('/static/')[1] || 'inline'),
            undrawn: [...document.querySelectorAll('img.sticker')].filter((i) => !i.naturalWidth).map((i) => i.src.split('/static/')[1]),
            faces: [...document.fonts].filter((f) => f.status === 'loaded').map((f) => f.family.replace(/"/g, '')),
            title: cs('#title', 'fontFamily').split(',')[0].replace(/"/g, ''),
            ground: cs('body', 'backgroundColor'), stage: cs('#stage', 'backgroundColor'), block: cs('.block', 'backgroundColor'),
            chosen: [cs('#list .nav-item[aria-current]', 'backgroundColor'), cs('#list .nav-item[aria-current]', 'color')],
            primary: cs('.btn.primary', 'backgroundImage'), words: cs('#newSubject', 'color'),
            ring: (() => { document.getElementById('askText').focus(); getComputedStyle(document.getElementById('composer')).borderTopColor;
              for (const a of document.getAnimations()) if (a instanceof CSSTransition) a.finish();
              const c = cs('#composer', 'borderTopColor'); document.getElementById('askText').blur(); return c; })(),
            kinds: ['archive.webp', 'subject.webp', 'website.webp'].filter((name) =>
              ![...document.querySelectorAll('#list .tile img')].some((i) => i.src.endsWith('/art/' + name))),
            endless: document.getAnimations().filter((a) => a.effect && a.effect.getComputedTiming().iterations === Infinity
              && !/^(pulse|spin|re-spin|tl-pulse)$/.test(a.animationName || '')).map((a) => a.animationName || 'an animation'),
          };
        })()"""
        try:
            self.page.evaluate("window.studioTheme.set('light')")
            self.go(self.httpd.demo["app"])
            self.until("document.querySelectorAll('#list .tile img.sticker').length >= 4 && document.querySelector('.btn.primary') && "
                       "[...document.querySelectorAll('img.sticker')].every((i) => i.complete)", "the stickers loaded")
            light = self.page.evaluate(look)
            self.page.evaluate("window.studioTheme.set('dark')")
            self.page.pump(0.4)
            dark = self.page.evaluate(look)
        finally:
            self.page.evaluate(f"window.studioTheme.set({json.dumps(was)})")
        self.assertEqual({k: light[k] for k in ("studio", "sheets", "undrawn", "title", "kinds", "endless")},
                         {"studio": "reverse", "sheets": ["app.css", "css/render.css", "css/tools.css", "css/panels.css", "attach.css"],
                          "undrawn": [], "title": "Plus Jakarta Sans", "kinds": [], "endless": []})
        self.assertIn("Plus Jakarta Sans", light["faces"])
        self.assertNotIn("Bricolage Grotesque", light["faces"], "the shared look's face is loaded")
        self.assertEqual([light["ground"], light["stage"], light["block"]], ["rgb(235, 238, 243)", "rgb(246, 247, 250)", "rgb(255, 255, 255)"])
        self.assertEqual(light["chosen"], ["rgb(166, 74, 8)", "rgb(255, 255, 255)"])
        self.assertTrue(light["primary"].endswith("rgb(180, 83, 10))"), light["primary"])
        self.assertEqual([light["words"], light["ring"]], ["rgb(154, 69, 7)", "rgb(180, 83, 10)"])
        self.assertEqual([dark["ground"], dark["stage"], dark["block"]], ["rgb(14, 18, 25)", "rgb(21, 26, 34)", "rgb(27, 33, 43)"])
        self.assertEqual(dark["chosen"], ["rgb(166, 74, 8)", "rgb(255, 255, 255)"])
        self.assertEqual([dark["words"], dark["ring"]], ["rgb(246, 178, 107)", "rgb(242, 161, 74)"])

    def test_30_a_poll_while_settings_is_being_drawn_changes_nothing(self):
        """Settings reads its values before it draws its sections. A poll that lands in between (as one did while these
        checks went from page to page) has nothing to update yet, and must leave it at that: no error, nothing thrown."""
        said = self.page.evaluate("""(async () => {
          const real = window.fetch, log = console.error, errors = [], pause = (ms) => new Promise((r) => setTimeout(r, ms));
          console.error = (...args) => { errors.push(args.map(String).join(' ').slice(0, 120)); };
          window.fetch = (url, ...rest) => (String(url).includes('/api/settings') ? pause(2600).then(() => real(url, ...rest)) : real(url, ...rest));
          try {
            location.hash = '~tools';
            await pause(400);
            location.hash = '~settings';
            await pause(2300);   // longer than a poll's turn, so one has landed; Settings' values are not back yet
            const drawn = !!document.querySelector('#settingsPage .settings');
            let direct = 'kept';
            try { window.studioSettings.refresh(window.RE.state.checks); } catch (err) { direct = String(err); }
            return [drawn, direct, errors];
          } finally { window.fetch = real; console.error = log; }
        })()""")
        self.assertEqual(said, [False, "kept", []])
        self.until("document.querySelector('#settingsPage .settings')", "Settings drawn once its values are back")

    # ---- right-click options (docs/the-look.md, "Right-click options") ----

    def right_click(self, target):
        """A right-click near the top left of the element `target` (a JavaScript expression), as a mouse gives it: the
        element is scrolled to the top of what scrolls it, and clicked where it shows (a tool open with its results can
        be taller than the window, and what scrolls it ends under the page's top)."""
        self.page.evaluate(f"{target}.scrollIntoView({{ block: 'start' }})")
        self.page.pump(0.3)   # the scroll is over before the list opens: a scroll closes it
        x, y = self.page.evaluate(f"""(() => {{ const el = {target}; const r = el.getBoundingClientRect();
          let box = {{ left: Math.max(r.left, 0), top: Math.max(r.top, 0), right: Math.min(r.right, innerWidth), bottom: Math.min(r.bottom, innerHeight) }};
          for (let n = el.parentElement; n && n !== document.documentElement; n = n.parentElement) {{
            if (getComputedStyle(n).overflow === 'visible') continue;
            const c = n.getBoundingClientRect();
            box = {{ left: Math.max(box.left, c.left), top: Math.max(box.top, c.top), right: Math.min(box.right, c.right), bottom: Math.min(box.bottom, c.bottom) }};
          }}
          return [box.left + Math.min(60, (box.right - box.left) / 2), box.top + Math.min(14, (box.bottom - box.top) / 2)]; }})()""")
        for kind, button, buttons in (("mouseMoved", "none", 0), ("mousePressed", "right", 2), ("mouseReleased", "right", 0)):
            self.page.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": button, "buttons": buttons,
                                                        "clickCount": 0 if kind == "mouseMoved" else 1})
        self.page.pump(0.2)

    def menu_items(self):
        """The open list's options: [label, in red, turned off]; [] when none is open."""
        return self.page.evaluate("[...document.querySelectorAll('.ctx-menu .ctx-item')].map((b) =>"
                                  " [b.textContent, b.classList.contains('danger'), b.getAttribute('aria-disabled') === 'true'])")

    def options_of(self, target):
        self.right_click(target)
        items = self.menu_items()
        self.assertTrue(items, f"a right-click on {target} opened no list")
        return items

    def choose(self, label):
        self.page.evaluate(f"[...document.querySelectorAll('.ctx-menu .ctx-item')].find((b) => b.textContent === {json.dumps(label)}).click()")
        self.until("!document.querySelector('.ctx-menu')", f"choosing {label} left the list open")

    def confirm_in_dialog(self, label):
        self.page.evaluate(f"[...{OPEN_DIALOG}.querySelectorAll('button')].find((b) => b.textContent.trim() === {json.dumps(label)}).click()")

    def test_31_right_click_gives_a_things_own_options_and_delete_goes_the_studios_way(self):
        """A right-click on a subject, a finding, a tool and a run lists what its own buttons do, in their words, Delete
        last and in red, and each option does what its button does. Remove subject and Delete finding ask as the studio's
        own Remove asks, and remove it the same way. The menu's nav tabs keep the browser's own menu."""
        app = self.httpd.demo["app"]
        self.go(app)
        self.until("!document.getElementById('subjectPage').hidden && !document.getElementById('engineBtn').hidden",
                   "the subject page did not open")
        self.until("!(RE.state.job && RE.state.job.status === 'running')", "an earlier run did not end", timeout=60)
        # a subject in the list: Open, the bar's engine button in its own words, Subject settings, the path, Remove last
        row = f"document.querySelector('#list li[data-slug=\"{app}\"]')"
        engine = self.page.evaluate("document.getElementById('engineBtn').textContent.trim()")
        self.assertEqual(self.options_of(row), [["Open", False, False], [engine, False, False], ["Subject settings", False, False],
                                                ["Copy the path", False, False], ["Remove subject", True, False]])
        self.assertTrue(self.page.evaluate(f"{row}.classList.contains('ctx-on')"), "the subject is not marked while its list is open")
        self.escape()
        self.until("!document.querySelector('.ctx-menu')", "Escape did not close the list")
        tool = self.httpd.demo["tool"]
        self.right_click(f"document.querySelector('#list li[data-slug=\"{tool}\"]')")
        self.choose("Open")
        self.until(f"location.hash === {json.dumps('#' + tool)}", "Open did not open the subject")
        self.right_click(f"document.querySelector('#list li[data-slug=\"{tool}\"]')")
        self.choose("Subject settings")
        self.until(f"{OPEN_DIALOG} && {OPEN_DIALOG}.querySelector('#sd-name').value === 'Sync helper 0.9'",
                   "Subject settings did not open the subject's own dialog")
        self.escape()
        self.until(f"!{OPEN_DIALOG}", "Escape did not close Subject settings")
        # the menu's nav tabs keep the browser's own menu
        self.right_click("document.getElementById('openTools')")
        self.assertEqual(self.menu_items(), [], "a nav tab opened a list")

        # Remove subject, from a right-click: asked as the dialog's Remove asks, then gone as it goes (the target stays)
        sample = self.tmp / "samples" / "throwaway-sample.bin"
        sample.write_bytes(b"MZ invented bytes for a right-click check")
        slug = self.page.evaluate(f"RE.post('/api/subjects/new', {{ kind: 'executable', name: 'Throwaway sample',"
                                  f" path: {json.dumps(str(sample))} }}).then((r) => RE.refresh().then(() => r.slug))")
        self.assertTrue(slug, "the throwaway subject was not added")
        mine = f"document.querySelector('#list li[data-slug=\"{slug}\"]')"
        self.until(mine, "the throwaway subject is not in the list")
        self.right_click(mine)
        self.choose("Remove subject")
        self.until(OPEN_DIALOG, "Remove subject asked nothing")
        asked = self.page.evaluate(f"{OPEN_DIALOG}.textContent")
        self.assertIn("Remove Throwaway sample?", asked)
        self.assertIn("This forgets Throwaway sample here", asked)
        self.escape()
        self.until(f"!{OPEN_DIALOG}", "Escape did not close the question")
        self.page.pump(0.5)
        self.assertTrue(self.page.evaluate(f"!!{mine}"), "a subject went without a yes")
        self.right_click(mine)
        self.choose("Remove subject")
        self.until(OPEN_DIALOG, "Remove subject asked nothing the second time")
        self.confirm_in_dialog("Remove subject")
        self.until(f"!{mine} && !RE.state.subjects.some((s) => s.slug === {json.dumps(slug)})", "the subject was not removed")
        self.assertFalse((self.tmp / "data" / "subjects" / slug).exists(), "its folder on this PC is still there")
        self.assertTrue(sample.exists(), "the target file itself was touched")

        # a finding: Open, then what the buttons beside it do, Delete finding last
        self.go(app)
        self.until("document.querySelectorAll('#subjectPage:not([hidden]) .frow').length >= 3", "the subject's findings")
        self.close_finding()
        card = "document.querySelector('#subjectPage .frow')"
        tool_name = self.page.evaluate(f"{card}.dataset.tool")
        self.assertTrue(tool_name, "the newest finding names no tool")
        items = self.options_of(card)
        labels = [label for label, *_ in items]
        self.assertEqual(labels[0], "Open")
        tool_title = self.page.evaluate(f"RE.words.toolTitle({json.dumps(tool_name)})")   # its plain title, as the page names it
        for label in ("Run again", f"Open {tool_title} in Tools", "Copy JSON"):
            self.assertIn(label, labels)
        self.assertLess(labels.index("Run again"), labels.index(f"Open {tool_title} in Tools"))
        self.assertLess(labels.index(f"Open {tool_title} in Tools"), labels.index("Copy JSON"))
        self.assertEqual(items[-1], ["Delete finding", True, False])
        self.assertEqual([label for label, danger, _ in items if danger], ["Delete finding"])
        self.choose("Open")
        opened = f"!document.querySelector('#subjectPage .fd').hidden && {card}.querySelector('.frow-btn').getAttribute('aria-current') === 'true'"
        self.until(opened, "Open did not open the finding beside the list")
        self.assertEqual(self.options_of(card)[0][0], "Close", "an open finding's first option is not Close")
        self.choose("Close")
        self.until("document.querySelector('#subjectPage .fd').hidden", "Close did not close the finding")
        before, first = self.page.evaluate(f"[document.querySelectorAll('#subjectPage .frow').length, {card}.dataset.key]")
        self.right_click(card)
        self.choose("Run again")
        self.until(f"document.querySelectorAll('#subjectPage .frow').length === {before + 1}", "Run again added no finding", timeout=40)
        self.until(f"{card}.dataset.key !== {json.dumps(first)} && {opened}",
                   "Run again did not open its result, the newest finding, beside the list", timeout=20)
        self.close_finding()
        # Delete finding: asked first, then gone from the page and from this PC
        key = self.page.evaluate(f"{card}.dataset.key")
        total = lambda: self.page.evaluate(f"RE.api('/api/evidence?slug={app}').then((r) => r.total)")  # noqa: E731
        had = total()
        self.right_click(card)
        self.choose("Delete finding")
        self.until(OPEN_DIALOG, "Delete finding asked nothing")
        self.assertIn("Delete this finding?", self.page.evaluate(f"{OPEN_DIALOG}.textContent"))
        self.confirm_in_dialog("Delete finding")
        self.until(f"!document.querySelector('#subjectPage .frow[data-key=\"{key}\"]')", "the finding stayed on the page")
        self.assertEqual(total(), had - 1, "the finding is still kept")

        # Claude's reply: its copy button, in its words
        self.assertEqual(self.options_of("document.querySelector('#messages .msg.claude')"), [["Copy Claude’s reply", False, False]])
        self.escape()

        # a tool: Open and its star; once open, Run and the buttons under its form; a run: Show in findings, Remove last
        self.show_all(True)   # Binary Overview fits a program, not the demo's APK: listed under Show all
        self.until("!document.getElementById('toolsPage').hidden && document.getElementById('tool-binary_overview')", "the Tools page")
        self.clear_search()
        self.page.evaluate("document.querySelector('#toolsPage .tl-cat[data-view=\"all\"]').click();"
                           "{ const t = document.getElementById('tool-binary_overview'); if (t.classList.contains('open')) t.querySelector('.tl-toggle').click(); }")
        box = "document.getElementById('tool-binary_overview')"
        body = "document.getElementById('tool-binary_overview-body')"
        star = "Remove from favourites" if self.page.evaluate("RE.store.get('tools.favourites', []).includes('binary_overview')") else "Add to favourites"
        self.assertEqual([label for label, *_ in self.options_of(box)], ["Open", star])
        self.choose("Open")
        self.until(f"{box}.classList.contains('open') && {body} && !{body}.hidden && {body}.querySelector('form')",
                   "Open did not open the tool's form beside the list")
        self.assertEqual([label for label, *_ in self.options_of(box)],
                         ["Close", "Run", star, "Reset", "Copy arguments", "Paste arguments…"])
        runs = self.page.evaluate(f"{body}.querySelectorAll('.tl-run').length")
        self.choose("Run")
        self.until(f"{body}.querySelectorAll('.tl-run').length === {min(runs + 1, 5)} && "
                   f"!{body}.querySelector('.tl-run .tl-run-status').classList.contains('running')", "Run ran nothing", timeout=40)
        # the same run, listed under the tools as a run on the subject: Show in findings, Remove last
        listed = "[...document.querySelectorAll('#tlRuns .run')].find((r) => r.querySelector('.run-text b').textContent === 'Binary Overview')"
        self.until(listed, "the run is not listed under the tools")
        self.assertEqual(self.options_of(listed), [["Show in findings", False, False], ["Remove this result", True, False]])
        self.escape()
        self.until("!document.querySelector('.ctx-menu')", "Escape did not close the list")
        run = f"{body}.querySelector('.tl-run')"
        self.assertEqual(self.options_of(run), [["Show in findings", False, False], ["Remove this result", True, False]])
        self.choose("Remove this result")
        self.until(f"{body}.querySelectorAll('.tl-run').length === {min(runs + 1, 5) - 1}", "Remove this result removed nothing")
        self.assert_no_page_errors("using the right-click options")

    # ---- one head for every page ----

    def test_32_tools_and_settings_share_the_subjects_head_and_the_tools_side_stays_in_view(self):
        """Every page opens with the same head: its tile and sticker, its 24 px title (CLAUDE.md, "The look"). Tools and
        Settings, pages of their own, have the very same head, its height too wherever the head's buttons sit beside the
        title (from 900 px; under it they take a line of their own, and only Tools has any); a subject's has the same
        tile, title and sticker. The head stays put as the page under it scrolls, and the tools' side, held in view
        as the list scrolls, stays wholly in view under it, on a window short enough that the side scrolls on its own."""
        top = """(() => { const head = document.getElementById('top'), h1 = document.getElementById('title'), tile = head.querySelector('.head-tile');
          const img = tile && tile.querySelector('img');
          return { height: Math.round(head.getBoundingClientRect().height), title: getComputedStyle(h1).fontSize,
                   tile: tile && tile.getClientRects().length ? Math.round(tile.getBoundingClientRect().width) : 0,
                   art: img && img.getClientRects().length ? Math.round(img.getBoundingClientRect().width) : 0 }; })()"""
        side = """(() => { const page = document.getElementById('toolsPage'), side = page.querySelector('.tl-side');
          const p = page.getBoundingClientRect(), s = side.getBoundingClientRect();
          return { top: Math.round(document.getElementById('top').getBoundingClientRect().height), held: Math.abs(s.top - p.top
                   - parseFloat(getComputedStyle(page).paddingTop)) <= 1, below: s.bottom - Math.min(p.bottom, innerHeight),
                   tight: side.scrollHeight > side.clientHeight + 1 }; })()"""
        seen, tops, held, cut, tight = {}, [], [], [], False
        try:
            for width, height in LOOK_SIZES:
                self.size(width, height)
                for view, ready in (("~settings", "#settingsPage .settings"), ("~tools", "#toolsPage .tl-tool"),
                                    (self.httpd.demo["app"], "#subjectPage .frow")):
                    self.go(view)
                    self.until(f"!!document.querySelector({json.dumps(ready)}) && document.querySelector('#top .head-tile img')"
                               " && document.querySelector('#top .head-tile img').complete", f"{view} at {width} px")
                    self.settled()
                    seen[view, width] = self.page.evaluate(top)
            # the side, held as the list scrolls, on a window a little shorter than the side needs
            self.size(1536, 830)
            self.go("~tools")
            self.until("document.querySelector('#toolsPage .tl-side')", "the Tools page")
            self.page.pump(0.4)
            self.size(1536, self.page.evaluate("document.querySelector('#toolsPage .tl-side').scrollHeight") + 60)
            for by in (0, 40, 90, 140, 200, 400, 1200):
                self.page.evaluate(f"document.getElementById('toolsPage').scrollTop = {by}")
                self.page.pump(0.3)
                now = self.page.evaluate(side)
                tops.append(now["top"])
                if now["held"]:
                    held.append(by)
                    tight = tight or now["tight"]
                    if now["below"] > 0.5:
                        cut.append(f"scrolled {by} px: the side ends {now['below']:.0f} px below the window")
        finally:
            self.page.evaluate(f"({SCROLL})(0)")
            self.size(self.browser.width, self.browser.height)
        app = self.httpd.demo["app"]
        same = ("title", "tile", "art")
        differ = {width: [seen["~tools", width], seen["~settings", width]] for width, _ in LOOK_SIZES
                  if seen["~tools", width] != seen["~settings", width]
                  and (width >= 900 or {k: seen["~tools", width][k] for k in same} != {k: seen["~settings", width][k] for k in same})}
        self.assertEqual(differ, {}, "the Tools page's head is not Settings' (its height, title, tile and sticker; Tools first)")
        unlike = {width: [seen[app, width], seen["~settings", width]] for width, _ in LOOK_SIZES
                  if {k: seen[app, width][k] for k in same} != {k: seen["~settings", width][k] for k in same}}
        self.assertEqual(unlike, {}, "a subject's head has another title, tile or sticker than Settings' (the subject first)")
        self.assertEqual([width for width, _ in LOOK_SIZES if seen["~tools", width]["title"] != "24px"], [], "a title is not 24 px")
        self.assertEqual([width for width, _ in LOOK_SIZES if not seen["~tools", width]["art"]], [], "a head has no sticker")
        self.assertEqual(len(set(tops)), 1, f"the head moved as the page under it scrolled ({tops})")
        self.assertEqual(cut, [])
        self.assertTrue(held and tight, f"the side was never held with less room than it needs (held at {held})")

    # ---- the case: What's established beside Still open ----

    def engine_running(self, slug, unknowns=True):
        """Opens the subject with its engine running (started from its head if it is not), with REA's open questions
        listed when `unknowns`."""
        self.go(slug)
        self.until("!document.getElementById('subjectPage').hidden && !document.getElementById('engineBtn').hidden",
                   "the subject page did not open")
        self.until("!(RE.state.job && RE.state.job.status === 'running')", "an earlier run did not end", timeout=60)
        state = "((RE.current() || {}).engine || {}).state"
        if self.page.evaluate(state) != "running":
            self.page.evaluate("document.getElementById('engineBtn').click()")
        self.until(f"{state} === 'running'", "the subject's engine did not start", timeout=40)
        if unknowns:
            self.until("document.querySelectorAll('#subjectPage .uq-item').length >= 1", "Still open lists no question", timeout=30)

    def demo_unknowns(self):
        import fake_rea
        return fake_rea.DEMO_UNKNOWNS

    def test_33_the_case_sets_what_is_established_beside_what_is_still_open(self):
        """A subject's page is the case: What's established (the findings its evidence.jsonl keeps, newest first) beside
        Still open (REA's own unknowns, read from list_unknowns while its engine runs: counts by status, each question
        with its severity, its evidence for and against, Verify and Audit with Claude, and Record)."""
        app = self.httpd.demo["app"]
        unknowns = self.demo_unknowns()
        self.size(1536, 830)
        try:
            self.engine_running(app)
            self.close_finding()
            self.until(f"document.querySelectorAll('#subjectPage .uq-item').length === {len(unknowns)}", "Still open lists REA's questions")
            columns = self.page.evaluate("""(() => { const r = (s) => document.querySelector(s).getBoundingClientRect();
              const f = r('#pn-findings'), u = r('#pn-unknowns'); return [f.right <= u.left, Math.abs(f.top - u.top) < 2]; })()""")
            self.assertEqual(columns, [True, True], "What's established and Still open are not side by side")
            keys = self.page.evaluate("[...document.querySelectorAll('#pn-findings .frow')].map((li) => li.dataset.key)")
            kept = self.page.evaluate(f"RE.api('/api/evidence?slug={app}&limit=200').then((r) => r.items.map((e) => e.id || ('seq-' + e.seq)))")
            self.assertEqual(keys, kept, "What's established is not the findings kept, newest first")
            rows = self.page.evaluate("""[...document.querySelectorAll('#pn-unknowns .uq-item')].map((li) => ({
              key: li.dataset.key, question: li.querySelector('.uq-q').textContent.trim(),
              status: (li.querySelector('.st') || {}).dataset.status, severity: (li.querySelector('.sev') || {}).dataset.severity,
              words: [(li.querySelector('.st') || {}).textContent, (li.querySelector('.sev') || {}).textContent],
              evidence: [...li.querySelectorAll('.ev')].map((b) => (b.title || '') + ' ' + b.textContent) }))""")
            self.assertEqual([r["question"] for r in rows], [u["question"] for u in unknowns])
            self.assertEqual([r["status"] for r in rows], [u["status"] for u in unknowns])
            self.assertEqual([r["severity"] for r in rows], [u["severity"] for u in unknowns])
            plain = self.page.evaluate("[RE.words.STATUS, RE.words.SEVERITY]")
            self.assertEqual([r["words"] for r in rows], [[plain[0][u["status"]], plain[1][u["severity"]]] for u in unknowns], "the questions' plain words")
            for r, u in zip(rows, unknowns):
                for ev in u["supporting_evidence_ids"] + u["contradicting_evidence_ids"]:
                    self.assertTrue(any(ev in e for e in r["evidence"]), f"{u['question']}: {ev} is not among its evidence ({r['evidence']})")
            counts = Counter(u["status"] for u in unknowns)
            tiles = self.page.evaluate("[...document.querySelectorAll('#pn-unknowns .glance .g')].map((g) => "
                                       "[g.dataset.status, Number(g.querySelector('b').textContent)])")
            self.assertEqual(dict(tiles), dict(counts), "the counts by status are not REA's")
            # a count is a filter: only its questions, then all again
            self.page.evaluate("document.querySelector('#pn-unknowns .glance .g-open').click()")
            self.until(f"document.querySelectorAll('#pn-unknowns .uq-item').length === {counts['open']}", "the open count did not filter")
            self.page.evaluate("document.querySelector('#pn-unknowns .glance .g-open').click()")
            self.until(f"document.querySelectorAll('#pn-unknowns .uq-item').length === {len(unknowns)}", "the filter did not clear")
            # every question opens to Verify and Audit with Claude (a resolved one keeps its resolution); Record is in the head
            self.page.evaluate("document.querySelectorAll('#pn-unknowns .uq-q[aria-expanded=false]').forEach((q) => q.click())")
            self.page.pump(0.3)
            acts = self.page.evaluate("""[...document.querySelectorAll('#pn-unknowns .uq-item')].map((li) =>
              [...li.querySelectorAll('.uq-more button')].map((b) => b.textContent.trim()).filter(Boolean))""")
            for u, buttons in zip(unknowns, acts):
                if u["status"] != "resolved":
                    self.assertIn("Verify", buttons, u["question"])
                    self.assertIn("Audit with Claude", buttons, u["question"])
            self.assertTrue(self.page.evaluate("[...document.querySelectorAll('#pn-unknowns .block-acts button')]"
                                               ".some((b) => b.textContent.trim() === 'Record')"), "Still open has no Record")
            self.page.evaluate("document.querySelectorAll('#pn-unknowns .uq-q[aria-expanded=true]').forEach((q) => q.click())")
            self.assert_view_is_sound("the case")
        finally:
            self.size(self.browser.width, self.browser.height)

    def test_34_still_open_says_the_engine_must_run_and_shows_nothing_from_before(self):
        """REA keeps its open questions in its running engine and drops them when it closes, so Still open never shows a
        list from before as if it were current: with the engine closed it says so plainly, with Start engine."""
        closed_note = ("(() => { const c = document.querySelector('#pn-unknowns .closed'); return !!c && !c.hidden && "
                       "/Shown while the engine runs/.test(c.textContent) && !!c.querySelector('[data-act=u-start]') && "
                       "![...document.querySelectorAll('#pn-unknowns .uq-item, #pn-unknowns .glance .g')].some((el) => el.getClientRects().length); })()")
        self.go(self.httpd.demo["older"])
        self.until("document.querySelectorAll('#subjectPage .frow').length >= 3", "the older subject's findings")
        self.until(closed_note, "a subject whose engine is closed does not say Still open needs it running")
        # the subject whose engine runs: its questions, then closed: none of them left on the page
        self.engine_running(self.httpd.demo["app"])
        self.page.evaluate("document.getElementById('engineBtn').click()")
        self.until("((RE.current() || {}).engine || {}).state === 'stopped'", "the engine did not close", timeout=30)
        self.until(closed_note, "closing the engine left its questions on the page")
        # Start engine, from Still open itself: the questions come back
        self.page.evaluate("document.querySelector('#pn-unknowns .closed [data-act=u-start]').click()")
        self.until(f"document.querySelectorAll('#pn-unknowns .uq-item').length === {len(self.demo_unknowns())}",
                   "Start engine in Still open did not bring REA's questions", timeout=40)

    def test_35_every_ladder_has_its_bars_and_its_word(self):
        """REA's confidence as a ladder: observed three bars, derived two, inferred one, each in its colour, always with
        its word nearby; each finding's the confidence REA gave it. On the rows, the open finding, the filter chips,
        What Claude ran and the Tools page's runs."""
        self.engine_running(self.httpd.demo["app"], unknowns=False)
        self.close_finding()
        found, looked = [], Counter()
        seen = self.page.evaluate(f"({LADDERS})()")
        found += seen["found"]
        looked.update(seen["looked"])
        # each row's ladder is the confidence REA gave that finding (none where it gave none)
        rows = self.page.evaluate("""RE.api('/api/evidence?slug=' + RE.current().slug + '&limit=200').then((r) => r.items.map((e) => {
          const c = e.evidence && typeof e.evidence === 'object' ? e.evidence.confidence : null;
          const li = document.querySelector(`#pn-findings .frow[data-key="${e.id}"]`);
          const l = li && li.querySelector('.frow-btn > .ladder');
          return [e.tool, e.error ? 'failed' : ({ observed: 'obs', derived: 'der', inferred: 'inf' })[c] || 'none',
                  !li ? 'not listed' : l ? (['obs', 'der', 'inf'].find((k) => l.classList.contains(k)) || 'empty')
                    : li.querySelector('.frow-mark.bad') ? 'failed' : 'none'];
        }))""")
        self.assertEqual([r for r in rows if r[1] != r[2]], [], "rows whose ladder is not the confidence REA gave (tool, REA's, drawn)")
        # the open finding's chip, the trail and the filter chips
        self.open_finding(self.page.evaluate("document.querySelector('#pn-findings .frow[data-tool=procedure_pseudo_code]').dataset.key"),
                          "Procedure Pseudo Code")
        seen = self.page.evaluate(f"({LADDERS})()")
        found += seen["found"]
        looked.update(seen["looked"])
        self.assertTrue(self.page.evaluate("/Worked out/.test((document.querySelector('#subjectPage .fd-head .conf.der') || {}).textContent)"),
                        "the open finding's head does not say Worked out beside its ladder")
        self.close_finding()
        self.go("~tools")
        self.until("document.querySelectorAll('#tlRuns:not([hidden]) .run .ladder').length >= 1", "the Tools page lists no finished run")
        seen = self.page.evaluate(f"({LADDERS})()")
        found += seen["found"]
        looked.update(seen["looked"])
        self.assertEqual(found, [])
        self.assertTrue(all(looked[word] >= 2 for word in ("observed", "derived", "inferred")), f"too few ladders of each kind: {dict(looked)}")

    def test_36_what_claude_ran_matches_steps_to_findings_and_never_guesses(self):
        """Claude's answer ends with the tools it ran, each one click from the finding it recorded, matched by the tool,
        the arguments and the time and nothing else; a step with no finding so matched shows no ladder."""
        cases = self.page.evaluate(MATCH_CASES)
        self.assertEqual(cases, {
            "same": ["a"], "keyOrder": ["a"], "otherArgs": [None], "extraArg": [None], "otherTool": [None], "before": [None],
            "aMoment": ["a"], "afterTheRun": [None], "beforeTheRun": [None], "byTools": [None], "inOrder": ["a", "b"],
            "oneForTwo": ["a", None], "keptNoArgs": [None], "noTool": [None], "webPinned": ["a"], "notWebPinned": [None],
            "stillRunning": ["a"]})
        app = self.httpd.demo["app"]
        self.engine_running(app, unknowns=False)
        self.close_finding()
        # the demo's answer: six calls, each a button with its finding's ladder, opening that finding
        trail = "[...document.querySelectorAll('#messages .msg.claude')][IDX].querySelectorAll('.trail-list li')"
        first = trail.replace("IDX", "0")
        self.until(f"{first}.length === 6", "the demo's answer has no trail of its six calls")
        steps = self.page.evaluate(f"""[...{first}].map((li) => {{ const b = li.querySelector('button.trail-row'), l = li.querySelector('.ladder');
          return [li.dataset.tool, !!b, l ? ['obs', 'der', 'inf'].find((k) => l.classList.contains(k)) : null]; }})""")
        self.assertEqual(steps, [["list_strings", True, "obs"], ["inspect_android_package", True, "obs"], ["search_strings", True, "obs"],
                                 ["trace_android_references", True, "inf"], ["procedure_pseudo_code", True, "der"], ["get_call_graph", True, "der"]])
        self.page.evaluate(f"[...{first}][4].querySelector('button').click()")
        self.until("!document.querySelector('#subjectPage .fd').hidden && document.getElementById('fdTitle').textContent === 'Procedure Pseudo Code' && "
                   "document.querySelector('#pn-findings .frow-btn[aria-current=true]').closest('.frow').dataset.tool === 'procedure_pseudo_code'",
                   "a step did not open its own finding")
        self.close_finding()
        # a call whose arguments were too long to keep: its finding is recorded, its step stays unmatched, with no ladder
        count = self.page.evaluate("document.querySelectorAll('#messages .msg.claude').length")
        with support.env(FAKE_CLAUDE_TOOL="list_strings,inspect_android_package",
                         FAKE_CLAUDE_ARGS=json.dumps([{"detail": "summary", "note": "x" * 5000}, {}])):
            self.page.evaluate("{ const box = document.getElementById('askText'); box.focus(); box.value = 'List the strings, then the package.';"
                               " box.dispatchEvent(new Event('input', {bubbles: true})); document.getElementById('sendBtn').click(); }")
            self.until(f"document.querySelectorAll('#messages .msg.claude').length === {count + 1} && "
                       "!(RE.state.job && RE.state.job.status === 'running')", "Claude's answer did not come", timeout=60)
        last = trail.replace("IDX", str(count))
        self.until(f"{last}.length === 2", "the answer's trail does not list its two calls")
        self.page.pump(0.5)
        steps = self.page.evaluate(f"""[...{last}].map((li) => [li.dataset.tool, !!li.querySelector('button.trail-row'),
          !!li.querySelector('.ladder'), !!li.querySelector('.trail-none'), li.title || (li.querySelector('button') || {{}}).title || ''])""")
        self.assertEqual([s[:4] for s in steps], [["list_strings", False, False, True], ["inspect_android_package", True, True, False]])
        # its hover says so (a sentence now, REA's call under it)
        self.assertIn("no finding matched", steps[0][4].lower())
        self.assertIn("REA’s call: list_strings ", steps[0][4])
        recorded = self.page.evaluate(f"RE.api('/api/evidence?slug={app}&tool=list_strings').then((r) => r.items.some((e) => "
                                      "e.arguments && e.arguments.note && e.arguments.note.length === 5000))")
        self.assertTrue(recorded, "the call's finding was not recorded")

    def test_37_a_finding_shows_what_it_bears_on(self):
        """Bears on: an open finding lists REA's open questions whose evidence names it (for or against), with their
        status, and the other findings that bear on each the same way; a question opens in Still open."""
        self.engine_running(self.httpd.demo["app"])

        def row(tool):
            return self.page.evaluate(f"document.querySelector('#pn-findings .frow[data-tool={tool}]').dataset.key")
        box = """[...document.querySelectorAll('#subjectPage .fd .links .row')].map((r) => [r.classList.contains('sub') ? 'sub' : 'q',
          (r.querySelector('.st') || {}).dataset ? (r.querySelector('.st') || { dataset: {} }).dataset.status || '' : '',
          r.classList.contains('sub') ? ((r.querySelector('.ev') || {}).title || '').split('\\n').find((l) => l.startsWith('REA’s evidence id: ')) || '' : (r.querySelector('.link-q') || {}).textContent || '',
          r.classList.contains('sub') ? (r.querySelector('.other') || {}).textContent || '' : (r.querySelector('.tag') || {}).textContent || ''])"""
        self.open_finding(row("search_strings"), "Search Strings")
        self.until("!document.querySelector('#subjectPage .fd .links').hidden && document.querySelectorAll('#subjectPage .fd .links .row').length >= 2",
                   "the open finding does not say what it bears on")
        self.assertEqual(self.page.evaluate(box), [["q", "investigating", "Can the release flavour reach the staging URL?", "for it"],
                                                   ["sub", "", "REA’s evidence id: ev_77d0e6a4", "Procedure Pseudo Code"]])
        self.assertEqual(self.page.evaluate("document.querySelector('#subjectPage .fd .links .st').textContent"), "Being looked into")
        # the question opens in Still open, its row open and focused
        self.page.evaluate("document.querySelector('#subjectPage .fd .links .link-q').click()")
        self.until("document.querySelector('#subjectPage .fd').hidden && (() => { const q = document.querySelector('#pn-unknowns .uq-item[data-key=unk_1] .uq-q');"
                   " return !!q && q.getAttribute('aria-expanded') === 'true' && q.closest('.uq-item').contains(document.activeElement); })()",
                   "the question did not open in Still open")
        self.page.evaluate("document.querySelector('#pn-unknowns .uq-item[data-key=unk_1] .uq-q').click()")
        # a finding a contradicted question names; one no question names
        self.open_finding(row("search_android_classes"), "Search Android Classes")
        self.until("document.querySelectorAll('#subjectPage .fd .links .row').length >= 1", "its Bears on")
        self.assertEqual(self.page.evaluate(box)[0][:2], ["q", "contradicted"])
        self.open_finding(row("list_strings"), "List Strings")
        self.until("/None of REA’s open questions names this finding yet/.test(document.querySelector('#subjectPage .fd .links').textContent)",
                   "a finding no question names does not say so")
        self.close_finding()
        # with its engine closed, it says where the questions are
        self.go(self.httpd.demo["older"])
        self.until("document.querySelectorAll('#subjectPage .frow').length >= 3", "the older subject's findings")
        self.open_finding(self.page.evaluate("document.querySelector('#pn-findings .frow').dataset.key"))
        self.until("/start it to see the ones this finding bears on/.test(document.querySelector('#subjectPage .fd .links').textContent)",
                   "with the engine closed, Bears on does not say the engine must run")
        self.close_finding()

    def test_38_the_bench_says_what_rea_has_to_work_with(self):
        """The bench: REA and its version, lit while its engine runs for this subject; the backends this kind of subject
        needs, on or off as REA was handed them; a debug session as an instrument of its own, with Status and Close; and
        whether Claude may change state."""
        app = self.httpd.demo["app"]
        self.engine_running(app, unknowns=False)
        bench = """(() => { const b = document.getElementById('bench'), rea = b.querySelector('.inst-rea'), perm = b.querySelector('.perm');
          const words = (el) => [...el.childNodes].filter((n) => n.nodeType === 3 || (n.nodeType === 1 && !n.classList.contains('sr-only') && n.tagName !== 'BUTTON'))
            .map((n) => n.textContent).join('').trim();
          return { rea: [words(rea), ['on', 'off', 'busy'].find((k) => rea.classList.contains(k))],
                   backends: [...b.querySelectorAll('.inst:not(.inst-rea):not(.inst-session)')].map((i) => [words(i), !i.classList.contains('off'), i.title.split(':')[0]]),
                   sessions: [...b.querySelectorAll('.inst-session')].map((s) => [s.getAttribute('aria-label'), [...s.querySelectorAll('button')].map((x) => x.textContent.trim())]),
                   perm: [words(perm), perm.classList.contains('warn')] }; })()"""
        want = self.page.evaluate("""(() => { const list = RE.state.checks.backends;
          return ['jadx', 'apktool', 'ghidra', 'java', 'adb', 'frida'].map((id) => list.find((b) => b.id === id)).filter(Boolean).map((b) => [b.label, !!b.in_use]); })()""")
        version = self.page.evaluate("RE.state.checks.rea.version")
        now = self.page.evaluate(bench)
        self.assertEqual(now["rea"], [f"REA {version}", "on"])
        self.assertEqual([[label, on] for _, on, label in now["backends"]], want, "the archive's backends, on or off as REA was handed them")
        self.assertEqual(now["sessions"], [])
        self.assertEqual(now["perm"], ["Claude can’t change state", False])
        # Settings let Claude change state: the bench says so, in the warning's colour
        perm = f"JSON.stringify(({bench}).perm)"
        try:
            self.page.evaluate("RE.post('/api/settings', { values: { claude_destructive: true } }).then(() => RE.refresh())")
            self.until(f"{perm} === JSON.stringify(['Claude may change state', true])", "the bench does not say Claude may change state")
        finally:
            self.page.evaluate("RE.post('/api/settings', { values: { claude_destructive: false } }).then(() => RE.refresh())")
        self.until(f"{perm} === JSON.stringify(['Claude can’t change state', false])", "the bench did not go back")
        # a debug session: its own instrument, standing in for its backend, with Status and Close; Close asks, then it goes
        self.page.evaluate(f"RE.runTool({json.dumps(app)}, 'start_frida_session', {{}}, {{ confirmed: true, source: 'tools' }}).then(() => RE.refresh())")
        self.until("document.querySelectorAll('#bench .inst-session').length === 1", "the debug session is not on the bench", timeout=30)
        now = self.page.evaluate(bench)
        self.assertTrue(now["sessions"][0][0].startswith("Frida session "), now["sessions"])
        self.assertEqual(now["sessions"][0][1], ["Status", "Close"])
        self.assertNotIn("Frida", [label for _, _, label in now["backends"]], "Frida shows twice: as its session and as a backend")
        self.page.evaluate("document.querySelector('#bench .inst-session [data-act=close]').click()")
        self.until(OPEN_DIALOG, "Close asked nothing")
        self.confirm_in_dialog("Close session")
        self.until("document.querySelectorAll('#bench .inst-session').length === 0", "the closed session stayed on the bench", timeout=30)
        self.assertEqual([[label, on] for _, on, label in self.page.evaluate(bench)["backends"]], want)
        # a website: its browser, and Chrome; another subject's engine running, this one's REA is off
        self.go(self.httpd.demo["website"])
        self.until("document.querySelector('#bench .inst-rea') && /Browser/.test(document.getElementById('bench').textContent)", "the website's bench")
        now = self.page.evaluate(bench)
        self.assertEqual(now["rea"], [f"REA {version}", "off"])
        self.assertEqual([name for name, *_ in now["backends"]], ["Browser", "Chrome"])

    def test_39_each_tool_shows_how_far_it_reaches(self):
        """Every tool in REA's catalogue marked as REA marks it: changes state (it asks first), may reach outside (a device,
        a browser), or read-only, quietly, when it is neither."""
        self.go("~tools")
        self.until("document.querySelectorAll('#toolsPage .tl-tool').length > 0", "the Tools page lists no tools")
        self.clear_search()
        said = self.page.evaluate("""RE.catalog().then((cat) => {
          const flag = (t, key, hint) => (typeof t[key] === 'boolean' ? t[key] : !!(t.annotations && t.annotations[hint]));
          const WORDS = { write: 'changes state', world: 'may reach outside', read: 'read-only' };
          const out = { tools: 0, kinds: {}, wrong: [] };
          for (const c of cat.categories) for (const t of c.tools) {
            const want = [];
            if (flag(t, 'destructive', 'destructiveHint')) want.push('write');
            if (flag(t, 'open_world', 'openWorldHint')) want.push('world');
            if (!want.length && flag(t, 'read_only', 'readOnlyHint')) want.push('read');
            const row = document.getElementById('tool-' + t.name);
            if (!row) { out.wrong.push(t.name + ': no row'); continue; }
            const marks = [...row.querySelectorAll('.tl-row-end .reach')];
            const drawn = marks.map((m) => ['write', 'world', 'read'].find((k) => m.classList.contains(k)));
            const words = marks.map((m) => m.textContent.trim());
            if (drawn.join() !== want.join() || words.join() !== want.map((k) => WORDS[k]).join()) out.wrong.push(`${t.name}: ${drawn.join('+') || 'none'}, not ${want.join('+') || 'none'}`);
            out.tools++;
            for (const k of want) out.kinds[k] = (out.kinds[k] || 0) + 1;
          }
          out.legend = [...document.querySelectorAll('#toolsPage .reach-legend .reach')].map((m) => m.textContent.trim());
          return out;
        })""")
        self.assertEqual(said["wrong"], [])
        self.assertGreaterEqual(said["tools"], 20)
        self.assertTrue(all(said["kinds"].get(k) for k in ("write", "world", "read")), said["kinds"])
        self.assertEqual(said["legend"], ["read-only", "may reach outside: a device, a browser", "changes state: asks first"])

    def test_40_words_read_at_aa_in_both_themes(self):
        """Every word the page draws, in light and dark: a subject with a finding open and Claude's trail, a subject whose
        engine is closed, Tools with a form open and its runs, Settings, and the subject's settings and New subject."""
        was = self.page.evaluate("window.studioTheme.get()")
        low, words = [], 0
        app = self.httpd.demo["app"]

        def look(where):
            nonlocal words
            self.page.pump(0.3)
            self.page.evaluate(f"({SETTLE})()")
            seen = self.page.evaluate(f"({AA})()")
            words += seen["words"]
            low.extend(f"{where}: {f}" for f in seen["found"])
        self.size(1536, 830)
        try:
            for theme in ("light", "dark"):
                self.page.evaluate(f"window.studioTheme.set({json.dumps(theme)})")
                self.go(app)
                self.until("document.querySelectorAll('#pn-findings .frow').length >= 5", "the subject's findings")
                self.open_finding(self.page.evaluate("document.querySelector('#pn-findings .frow[data-tool=procedure_pseudo_code]').dataset.key"))
                look(f"{theme} subject with a finding open")
                self.close_finding()
                look(f"{theme} subject")
                self.go(self.httpd.demo["older"])
                self.until("document.querySelectorAll('#pn-findings .frow').length >= 3", "the older subject's findings")
                look(f"{theme} subject, engine closed")
                self.go("~tools/search_strings")
                self.until("document.querySelector('#tool-search_strings-body form')", "the search_strings form")
                look(f"{theme} Tools")
                self.go("~settings")
                self.until("document.querySelector('#settingsPage .settings')", "Settings")
                look(f"{theme} Settings")
                self.go(app)
                self.until("!document.getElementById('subjectPage').hidden", "the subject")
                self.page.evaluate("document.getElementById('subjectSettings').click()")
                self.until(OPEN_DIALOG, "the subject's settings")
                look(f"{theme} subject settings")
                self.escape()
                self.until(f"!{OPEN_DIALOG}", "the subject's settings did not close")
                self.go("~new")
                self.until(OPEN_DIALOG, "New subject")
                look(f"{theme} New subject")
                self.escape()
                self.until(f"!{OPEN_DIALOG}", "New subject did not close")
        finally:
            self.page.evaluate(f"window.studioTheme.set({json.dumps(was)})")
            self.size(self.browser.width, self.browser.height)
        self.assertEqual(low, [])
        self.assertGreater(words, 1000, "too few words were read for the check to mean anything")

    def tab_through(self, where, stops, problems):
        """Tab `stops` times from where focus is: at every stop a ring shows, and what has focus shows, uncovered."""
        names = []
        for _ in range(stops):
            self.page.key("Tab", "Tab", 9)
            self.page.pump(0.05)
            now = self.page.evaluate(f"({FOCUS_STOP})()")
            names.append(now["name"])
            if now["name"] != "body" and (not now["ring"] or not now["shows"] or now["covered"]):
                problems.append(f"{where}: {now['name']} (ring {now['ring']}, shows {now['shows']}, under {now['covered'] or 'nothing'})")
        return names

    def test_41_focus_shows_at_every_stop(self):
        """Tab through a subject (menu, head, bench, the case, Ask Claude), the Tools page (its long list and the runs held
        at its foot), Settings and a dialog: every stop shows its ring, in view, under nothing."""
        problems = []
        self.size(1536, 830)
        try:
            self.go(self.httpd.demo["app"])
            self.until("document.querySelectorAll('#pn-findings .frow').length >= 5", "the subject's findings")
            # a note left by an earlier check has gone (a toast is a moment's news, not part of the page walked)
            self.until("!document.querySelector('#toasts .toast')", "an earlier note stayed on", timeout=30)
            self.page.evaluate("document.getElementById('newSubject').focus()")
            stops = self.tab_through("subject", 140, problems)
            self.assertGreater(len(set(stops)), 60, "too few stops on a subject's page")
            self.go("~tools")
            self.until("document.querySelectorAll('#toolsPage .tl-tool').length > 0 && !document.getElementById('tlRuns').hidden",
                       "the Tools page and its runs")
            self.clear_search()
            self.page.evaluate("document.getElementById('tlSearch').focus()")
            self.tab_through("Tools", 120, problems)
            self.go("~settings")
            self.until("document.querySelector('#settingsPage .settings')", "Settings")
            self.page.evaluate("document.getElementById('openSettings').focus()")
            self.tab_through("Settings", 100, problems)
            self.go("~new")
            self.until(OPEN_DIALOG, "New subject")
            self.tab_through("New subject", 30, problems)
            self.escape()
            self.until(f"!{OPEN_DIALOG}", "New subject did not close")
        finally:
            self.size(self.browser.width, self.browser.height)
        self.assertEqual(problems, [])

    def test_42_no_holes_at_the_owners_widths(self):
        """At 1356, 1536 and 1600 px, no grid of cards leaves a card's room empty in its last row: the case, an open
        finding's provenance, Tools with a form open, Settings, a website subject, and the two dialogs."""
        holes, grids = [], 0
        app = self.httpd.demo["app"]

        def look(where):
            nonlocal grids
            self.page.pump(0.4)
            seen = self.page.evaluate(f"({HOLES})()")
            grids += seen["grids"]
            holes.extend(f"{where}: {f}" for f in seen["found"])
        try:
            for width, height in ((1356, 830), (1536, 830), (1600, 900)):
                self.size(width, height)
                self.go(app)
                self.until("document.querySelectorAll('#pn-findings .frow').length >= 5", "the subject's findings")
                self.close_finding()
                look(f"{width} subject")
                self.open_finding(self.page.evaluate("document.querySelector('#pn-findings .frow[data-tool=procedure_pseudo_code]').dataset.key"))
                look(f"{width} subject with a finding open")
                self.close_finding()
                self.page.evaluate("document.getElementById('subjectSettings').click()")
                self.until(OPEN_DIALOG, "the subject's settings")
                look(f"{width} subject settings")
                self.escape()
                self.until(f"!{OPEN_DIALOG}", "the subject's settings did not close")
                self.go(self.httpd.demo["website"])
                self.until("document.querySelectorAll('#pn-findings .frow').length >= 1", "the website's findings")
                look(f"{width} website")
                self.go("~tools/search_strings")
                self.until("document.querySelector('#tool-search_strings-body form')", "the search_strings form")
                look(f"{width} Tools")
                self.go("~settings")
                self.until("document.querySelector('#settingsPage .settings')", "Settings")
                look(f"{width} Settings")
                self.go("~new")
                self.until(OPEN_DIALOG, "New subject")
                look(f"{width} New subject")
                self.escape()
                self.until(f"!{OPEN_DIALOG}", "New subject did not close")
        finally:
            self.size(self.browser.width, self.browser.height)
        self.assertEqual(holes, [])
        self.assertGreaterEqual(grids, 15, "too few grids of cards were looked at for the check to mean anything")

    def test_43_the_type_scale_holds(self):
        """14 px words, 24 px titles, 36 px buttons and fields (30 px small, 24 px extra small), nothing under 11 px or
        over 24 px, as drawn at the owner's 1536 x 830: a subject with a finding open, Tools with a form, Settings, and
        the two dialogs."""
        off, titles = [], []

        def look(where):
            seen = self.page.evaluate(f"({TYPE_SCALE})()")
            self.assertEqual(seen["body"], "14px", where)
            titles.extend(seen["titles"])
            off.extend(f"{where}: {f}" for f in seen["off"])
        self.size(1536, 830)
        try:
            self.go(self.httpd.demo["app"])
            self.until("document.querySelectorAll('#pn-findings .frow').length >= 5", "the subject's findings")
            self.close_finding()
            look("subject")
            self.open_finding(self.page.evaluate("document.querySelector('#pn-findings .frow[data-tool=procedure_pseudo_code]').dataset.key"))
            look("subject with a finding open")
            self.close_finding()
            self.page.evaluate("document.getElementById('subjectSettings').click()")
            self.until(OPEN_DIALOG, "the subject's settings")
            look("subject settings")
            self.escape()
            self.until(f"!{OPEN_DIALOG}", "the subject's settings did not close")
            self.go("~tools/search_strings")
            self.until("document.querySelector('#tool-search_strings-body form')", "the search_strings form")
            look("Tools")
            self.go("~settings")
            self.until("document.querySelector('#settingsPage .settings')", "Settings")
            look("Settings")
            self.go("~new")
            self.until(OPEN_DIALOG, "New subject")
            look("New subject")
            self.escape()
            self.until(f"!{OPEN_DIALOG}", "New subject did not close")
        finally:
            self.size(self.browser.width, self.browser.height)
        self.assertEqual(off, [])
        self.assertTrue(titles and set(titles) == {"24px"}, titles)

    # ---- plain words (the owner, 18 Dec 2026: "it shows weird technical things here and there, train me too") ----

    LISTED = "[...document.querySelectorAll('#tlList .tl-tool')].filter((el) => !el.hidden).map((el) => el.dataset.name)"

    def test_44_the_tools_page_fits_the_subject_it_runs_on(self):
        """With a subject in Runs on, the list holds the tools REA's metadata says fit its kind (and an app bundle's
        platform): its fit keys meet the subject's. Show all lists every tool; the groups and their counts follow; the
        subject's own groups lead; a search offers what the fit leaves out, in all tools; a link to a tool that does not fit
        opens its form, saying so, and leaves the list fitted."""
        demo = self.httpd.demo
        fitted = """((slug) => { const s = RE.state.subjects.find((x) => x.slug === slug);
          return RE.catalog().then((cat) => cat.categories.flatMap((c) => c.tools)
            .filter((t) => Array.isArray(t.fits) && (t.fits.includes('any') || t.fits.some((k) => s.fit.includes(k)))).map((t) => t.name).sort()); })"""
        self.size(1536, 830)
        try:
            self.show_all(False)
            total = self.page.evaluate("RE.state.catalog.count")
            for slug, name, own_group in ((demo["website"], "this website", "Web, JS & Electron"), (demo["app"], "this APK", "Android & ADB"),
                                          (demo["tool"], "this program", None)):
                self.tools_on(slug)
                want = self.page.evaluate(f"({fitted})({json.dumps(slug)})")
                self.until(f"JSON.stringify({self.LISTED}.sort()) === {json.dumps(json.dumps(want, separators=(',', ':')))}",
                           f"the list for {name} is not the tools that fit it")
                self.assertLess(len(want), total)
                bar = self.page.evaluate("[document.getElementById('tlFitText').textContent, document.getElementById('tlAll').textContent,"
                                         " document.getElementById('tlAll').getAttribute('aria-pressed'), document.getElementById('tlCount').textContent,"
                                         " document.getElementById('tlSearch').placeholder]")
                self.assertTrue(bar[0].startswith(f"The {len(want)} tools that fit {name}, "), bar)
                self.assertEqual(bar[1:], [f"Show all {total} tools", "false", f"{len(want)} tools", f"Search the {len(want)} tools that fit"])
                cats = self.page.evaluate("[...document.querySelectorAll('#toolsPage .tl-cat')].map((b) => [b.dataset.view, Number(b.querySelector('.tl-cat-n').textContent.replace(/\\D/g, ''))])")
                groups = [c for c in cats if c[0] not in ("fav", "recent", "all")]
                self.assertTrue(groups and all(n > 0 for _, n in groups), f"{name}: a group with none of its tools is listed: {groups}")
                self.assertEqual(sum(n for _, n in groups), len(want))
                if own_group:
                    self.assertEqual(groups[0][0], own_group, f"{name}: its own tools' group does not lead")
                    first = self.page.evaluate("[...document.querySelectorAll('#tlList .tl-group')].find((g) => !g.hidden).querySelector('.tl-group-title').textContent")
                    self.assertEqual(first, own_group)
            # Show all: every tool, its switch pressed; again: the fitted list
            self.page.evaluate("document.getElementById('tlAll').click()")
            self.until(f"{self.LISTED}.length === {total} && document.getElementById('tlAll').getAttribute('aria-pressed') === 'true'", "Show all did not list every tool")
            self.assertTrue(self.page.evaluate("document.getElementById('tlFitText').textContent").startswith(f"All {total} of REA’s tools"))
            self.page.evaluate("document.getElementById('tlAll').click()")
            self.until(f"{self.LISTED}.length < {total}", "Show all did not turn off")
            # a search inside the fitted list offers what the fit leaves out, in all tools
            self.page.evaluate("{ const s = document.getElementById('tlSearch'); s.value = 'web page'; s.dispatchEvent(new Event('input', {bubbles: true})); }")
            self.until("!document.querySelector('#toolsPage .tl-more-fit').hidden", "a search in the fitted list does not offer the rest")
            more = self.page.evaluate("document.querySelector('#toolsPage .tl-more-fit button').textContent")
            self.assertRegex(more, r"^\d+ more match in all tools$")
            self.page.evaluate("document.querySelector('#toolsPage .tl-more-fit button').click()")
            self.until(f"document.getElementById('tlAll').getAttribute('aria-pressed') === 'true' && {self.LISTED}.includes('inspect_web_page')",
                       "the offer did not show the rest in all tools")
            self.clear_search()
            self.show_all(False)
            # a link to a tool that does not fit the program: its form opens and says so; the list stays fitted
            self.go("~tools/inspect_web_page")
            self.until("!document.getElementById('tool-inspect_web_page-body').hidden && !document.querySelector('#tool-inspect_web_page-body .tl-note.unfit').hidden",
                       "a tool that does not fit opened without saying so")
            self.assertIn("doesn’t fit this program", self.page.evaluate("document.querySelector('#tool-inspect_web_page-body .tl-note.unfit').textContent"))
            self.assertEqual(self.page.evaluate("document.getElementById('tlAll').getAttribute('aria-pressed')"), "false")
            self.assertNotIn("inspect_web_page", self.page.evaluate(self.LISTED))
            self.assert_view_is_sound("Tools fitted to a subject")
        finally:
            self.size(self.browser.width, self.browser.height)

    def test_45_each_tool_says_in_a_line_what_it_tells_you(self):
        """Every tool's row says its plain line (REA's own description when the studio has none, marked so); its form says
        it too, with REA's own words for it under Details."""
        self.show_all(True)
        said = self.page.evaluate("""RE.catalog().then((cat) => { const wrong = [];
          for (const t of cat.categories.flatMap((c) => c.tools)) {
            const row = document.getElementById('tool-' + t.name);
            const line = row && row.querySelector('.tl-desc').textContent;
            if (!t.plain) wrong.push(t.name + ': no plain line');
            else if (line !== t.plain) wrong.push(t.name + ': its row says ' + line);
            if (row && row.querySelector('.tl-toggle').getAttribute('title') !== 'REA’s name: ' + t.name) wrong.push(t.name + ': its raw name is not on hover');
          } return wrong; })""")
        self.assertEqual(said, [])
        self.go("~tools/search_strings")
        body = "document.getElementById('tool-search_strings-body')"
        self.until(f"{body} && !{body}.hidden && {body}.querySelector('.tl-said')", "the tool's form did not open")
        head = self.page.evaluate(f"""RE.catalog().then((cat) => {{ const t = cat.categories.flatMap((c) => c.tools).find((x) => x.name === 'search_strings');
          const d = {body}.querySelector('details.tl-raw'); const was = d.open; d.open = true;
          const out = [{body}.querySelector('.tl-said').textContent === t.plain, was, d.textContent.includes(t.description), d.textContent.includes('search_strings')];
          d.open = false; return out; }})""")
        self.assertEqual(head, [True, False, True, True], "the form's plain line, and REA's own words under its closed Details")

    def test_46_a_tools_form_speaks_plain_with_the_raw_names_on_hover(self):
        """Each field: a plain label (written from REA's description, or the plain reading of its name), its raw name on
        hover and under the form's Details; every check of the schema stays (a required field left empty is refused)."""
        self.go("~tools/search_strings")
        body = "document.getElementById('tool-search_strings-body')"
        self.until(f"{body} && {body}.querySelector('.f-field')", "the form did not open")
        fields = self.page.evaluate(f"[...{body}.querySelectorAll('.f-field')].map((f) => [f.dataset.key, f.querySelector('.f-label .f-name').textContent,"
                                    " f.querySelector('.f-label').getAttribute('title')])")
        named = {key: (label, hover) for key, label, hover in fields}
        self.assertEqual(named["pattern"], ("Text to search for", "REA’s name: pattern"))
        self.assertEqual(named["case_sensitive"], ("Match upper and lower case exactly", "REA’s name: case_sensitive"))
        self.assertTrue(all(hover == f"REA’s name: {key}" and "_" not in label for key, (label, hover) in named.items()), named)
        details = self.page.evaluate(f"(() => {{ const d = {body}.querySelector('details.f-raw'); return [d.open, [...d.querySelectorAll('dd code')].map((c) => c.textContent)]; }})()")
        self.assertEqual(details, [False, list(named)])
        # a field REA describes: its plain help, REA's own description under Details (open_binary's path)
        self.go("~tools/open_binary")
        ob = "document.getElementById('tool-open_binary-body')"
        self.until(f"{ob} && {ob}.querySelector('.f-field[data-key=path]')", "open_binary's form did not open")
        path = self.page.evaluate(f"RE.catalog().then((cat) => {{ const t = cat.categories.flatMap((c) => c.tools).find((x) => x.name === 'open_binary');"
                                  f" const f = {ob}.querySelector('.f-field[data-key=path]'); return [f.querySelector('.f-name').textContent, t.fields.path.label,"
                                  f" (f.querySelector('.f-hint') || {{}}).textContent || '', t.fields.path.help]; }})")
        self.assertEqual(path[0], path[1])
        self.assertEqual(path[2], path[3])
        # the checks stay: the required pattern left empty is refused, by its plain label
        self.go("~tools/search_strings")
        self.until(f"{body} && !{body}.hidden", "the form did not come back")
        self.page.evaluate(f"{{ const i = {body}.querySelector('.f-field[data-key=pattern] input'); i.value = ''; i.dispatchEvent(new Event('input', {{bubbles: true}})); }}")
        self.page.evaluate("document.querySelector('#toolsPage button[aria-label=\"Run Search Strings\"]').click()")
        self.until(f"{body}.querySelector('.f-field[data-key=pattern] input').getAttribute('aria-invalid') === 'true'", "an empty required field was not refused")
        self.assertEqual(self.page.evaluate(f"{body}.querySelector('.f-field[data-key=pattern] .f-error').textContent"), "Required.")

    def test_47_a_finding_speaks_plain_with_reas_terms_under_details(self):
        """A finding open: who read it, what it rests on, how sure, and when, in plain words; under its head what it was
        asked (by the fields' plain labels) and what the tool tells; REA's own terms (provider, authority, confidence,
        evidence id, predicate, the call) under a Details fold, closed until asked for."""
        self.go(self.httpd.demo["app"])
        self.until("document.querySelectorAll('#pn-findings .frow').length >= 5", "the subject's findings")
        self.open_finding(self.page.evaluate("document.querySelector('#pn-findings .frow[data-tool=procedure_pseudo_code]').dataset.key"))
        tiles = self.page.evaluate("[...document.querySelectorAll('#subjectPage .fd .prov-tile')].map((t) => [t.querySelector('small').textContent, t.querySelector('b').textContent.trim()])")
        self.assertEqual(tiles[:3], [["Read by", "JADX (the Android decompiler)"], ["Source", "The shipped file itself"],
                                     ["How sure", "Worked out: computed from what was seen"]])
        self.assertEqual(tiles[3][0], "Recorded")
        head = self.page.evaluate("[document.querySelector('#subjectPage .fd-head .fd-args').textContent, document.querySelector('#subjectPage .fd-head .fd-said').textContent]")
        self.assertEqual(head[0], "Function: SyncClient.baseUrl")
        self.assertEqual(head[1], self.page.evaluate("RE.toolInfo('procedure_pseudo_code').plain"))
        raw = "document.querySelector('#subjectPage .fd details.ev-raw')"
        self.assertFalse(self.page.evaluate(f"{raw}.open"), "the raw terms show before they are asked for")
        self.page.evaluate(f"{raw}.open = true")
        rows = dict(self.page.evaluate(f"[...{raw}.querySelectorAll('dt')].map((dt) => [dt.textContent, dt.nextElementSibling.textContent.trim()])"))
        self.assertEqual({k: rows.get(k) for k in ("Provider", "Authority", "Confidence", "Evidence id", "Predicate", "Tool")},
                         {"Provider": "jadx", "Authority": "shipped-artifact", "Confidence": "derived", "Evidence id": "ev_77d0e6a4",
                          "Predicate": "android.procedure_pseudo_code", "Tool": "procedure_pseudo_code"})
        self.assertEqual(rows["Called with"], 'procedure_pseudo_code {"procedure":"SyncClient.baseUrl"}')
        hovers = self.page.evaluate("[...document.querySelectorAll('#subjectPage .fd .prov-tile b > span[title]')].map((s) => s.title)")
        self.assertEqual(hovers[:3], ["REA’s provider: jadx", "REA’s authority: shipped-artifact", "Worked out: computed from what was seen (REA: derived)"])
        # its limits, said as what they mean; its text from the target, with what that means
        self.assertTrue(self.page.evaluate("document.querySelector('#subjectPage .fd .ev-lims').textContent.startsWith('What it can’t tell you')"))
        self.assertTrue(self.page.evaluate("!!document.querySelector('#subjectPage .fd .ev-untrusted button.what')"))
        self.page.evaluate(f"{raw}.open = false")
        self.close_finding()

    def test_48_the_confidence_says_how_sure_in_plain_words(self):
        """REA's three levels in plain words wherever they show (the filter chips, a finding's chip, the rows), REA's own
        word on hover."""
        self.go(self.httpd.demo["app"])
        self.until("document.querySelectorAll('#pn-findings .frow').length >= 5", "the subject's findings")
        self.close_finding()
        chips = self.page.evaluate("['observed', 'derived', 'inferred'].map((k) => { const c = document.querySelector(`#pn-findings [data-act=filter-${k}]`);"
                                   " return [c.querySelector('span:not(.ladder)').textContent, c.title]; })")
        self.assertEqual([c[0] for c in chips], ["Seen directly", "Worked out", "Likely"])
        self.assertEqual([c[1].endswith(f"(REA: {w})") for c, w in zip(chips, ("observed", "derived", "inferred"))], [True, True, True])
        words = self.page.evaluate("[...document.querySelectorAll('#pn-findings .frow .conf')].map((c) => [c.textContent, c.title])")
        self.assertTrue(words and all(w in ("Seen directly", "Worked out", "Likely") and "(REA: " in t for w, t in words), words)

    def test_49_still_open_speaks_plain(self):
        """Still open's questions: their state and how much each matters in plain words (REA's on hover), the evidence for
        and against named as its finding is, and how sure an answer must be."""
        self.engine_running(self.httpd.demo["app"])
        self.close_finding()
        first = "document.querySelector('#pn-unknowns .uq-item[data-key=unk_1]')"
        said = self.page.evaluate(f"[{first}.querySelector('.st').textContent, {first}.querySelector('.st').title, {first}.querySelector('.sev').textContent,"
                                  f" {first}.querySelector('.sev').title, [...{first}.querySelectorAll('.ev')].map((b) => [b.textContent, b.title]),"
                                  f" [...{first}.querySelectorAll('.tag')].map((t) => t.textContent)]")
        self.assertEqual(said[:4], ["Being looked into", "REA: investigating", "Matters a lot", "How much it matters (REA’s severity: high)"])
        self.assertEqual([text for text, _ in said[4]], ["Search Strings", "Procedure Pseudo Code"])
        self.assertTrue(all("REA’s evidence id: ev_" in hover for _, hover in said[4]), said[4])
        self.assertIn("answer must be: seen directly", said[5])
        tiles = self.page.evaluate("[...document.querySelectorAll('#pn-unknowns .glance .g small')].map((s) => s.textContent)")
        self.assertTrue(tiles and set(tiles) <= set(self.page.evaluate("Object.values(RE.words.STATUS)")), tiles)

    def test_50_what_claude_ran_shows_plain_titles_and_the_calls_under_details(self):
        """The trail names each call by its tool's plain title, REA's call on hover, and lists every call as REA got it
        under a Details fold."""
        self.go(self.httpd.demo["app"])
        trail = "[...document.querySelectorAll('#messages .msg.claude')][0]"
        self.until(f"{trail} && {trail}.querySelectorAll('.trail-list li').length === 6", "the demo's answer has no trail")
        rows = self.page.evaluate(f"[...{trail}.querySelectorAll('.trail-list li')].map((li) => [li.dataset.tool, li.querySelector('.step').textContent.split(' · ')[0],"
                                  f" (li.querySelector('button') || li).getAttribute('title') || ''])")
        for tool, shown, hover in rows:
            self.assertEqual(shown, self.page.evaluate(f"RE.words.toolTitle({json.dumps(tool)})"))
            self.assertIn(f"REA’s call: {tool} ", hover)
        calls = self.page.evaluate(f"(() => {{ const d = {trail}.querySelector('details.trail-calls'); return [d.open, [...d.querySelectorAll('code')].map((c) => c.textContent)]; }})()")
        self.assertFalse(calls[0])
        # (a subject's file keeps its keys sorted, so a call's arguments come back in that order)
        self.assertEqual(calls[1], ['list_strings {"detail":"summary"}', "inspect_android_package {}", 'search_strings {"mode":"literal","pattern":"staging"}',
                                    'trace_android_references {"name":"BuildConfig.FLAVOR"}', 'procedure_pseudo_code {"procedure":"SyncClient.baseUrl"}',
                                    'get_call_graph {"address":"SyncClient.baseUrl"}'])

    def guide_ready(self):
        self.go("~guide")
        self.until("!document.getElementById('guidePage').hidden && document.querySelectorAll('#guidePage .lesson').length === 8", "the Guide did not open")

    def test_51_the_guide_teaches_with_lessons_recipes_and_its_words(self):
        """Guide sits in the menu under Tools and Settings, with its sticker and no count; it opens its eight lessons, each
        with its picture in the theme shown; its recipes for a website and an APK, each tool one click from the Tools page
        and the question one click from the subject's Ask box; and its glossary."""
        foot = self.page.evaluate("[...document.querySelectorAll('.side-foot .nav-item')].map((b) => [b.id, b.textContent.trim(), !!b.querySelector('.tile img.sticker')])")
        self.assertEqual([f[0] for f in foot], ["openTools", "openSettings", "openGuide"])
        self.assertEqual(foot[2][1:], ["Guide", True])
        self.page.evaluate("document.getElementById('openGuide').click()")
        self.guide_ready()
        self.assertEqual(self.page.evaluate("[document.getElementById('title').textContent, location.hash, document.getElementById('openGuide').getAttribute('aria-current')]"),
                         ["Guide", "#~guide", "page"])
        lessons = self.page.evaluate("[...document.querySelectorAll('#guidePage .lesson h3')].map((h) => h.textContent.replace(/^\\d+/, ''))")
        import test_guide
        self.assertEqual(lessons, test_guide.LESSONS)
        was = self.page.evaluate("window.studioTheme.get()")
        try:
            for theme in ("light", "dark"):
                self.page.evaluate(f"window.studioTheme.set({json.dumps(theme)})")
                self.page.evaluate("document.querySelectorAll('#guidePage .shot-frame img').forEach((i) => { i.loading = 'eager'; })")
                shown = f"[...document.querySelectorAll('#guidePage .shot-frame img.when-{theme}')]"
                self.until(f"{shown}.length === 8 && {shown}.every((i) => i.complete && i.naturalWidth > 0 && i.getClientRects().length > 0)",
                           f"a lesson's {theme} picture did not show", timeout=30)
                other = "dark" if theme == "light" else "light"
                self.assertEqual(self.page.evaluate(f"[...document.querySelectorAll('#guidePage .shot-frame img.when-{other}')].filter((i) => i.getClientRects().length).length"), 0)
        finally:
            self.page.evaluate(f"window.studioTheme.set({json.dumps(was)})")
        # a picture opens larger, and closes back to its button
        self.page.evaluate("document.querySelector('#guidePage .shot-frame').focus(); document.querySelector('#guidePage .shot-frame').click()")
        self.until(f"{OPEN_DIALOG} && {OPEN_DIALOG}.querySelector('.shot-big img')", "a picture did not open larger")
        self.escape()
        self.until(f"!{OPEN_DIALOG} && document.activeElement === document.querySelector('#guidePage .shot-frame')", "closing the picture lost focus")
        # the recipes: a website's and an APK's; a tool opens on the Tools page; the question goes to the subject's Ask box
        cols = self.page.evaluate("[...document.querySelectorAll('#guidePage .recipe-col')].map((c) => [c.dataset.kind, c.querySelectorAll('.recipe').length])")
        self.assertEqual(cols, [["website", 4], ["archive", 4]])
        self.page.evaluate("document.querySelector('#guidePage .recipe-col[data-kind=website] .recipe-tools button').click()")
        self.until("location.hash === '#~tools/analyze_web_bundle' && !document.getElementById('tool-analyze_web_bundle-body').hidden",
                   "a recipe's tool did not open on the Tools page")
        self.guide_ready()
        ask = "[...document.querySelectorAll('#guidePage .recipe-col[data-kind=archive] .recipe-acts button')].find((b) => /^Ask about /.test(b.textContent))"
        self.until(ask, "an APK recipe offers no subject to ask on")
        self.page.evaluate(f"{ask}.click()")
        self.until(f"location.hash === {json.dumps('#' + self.httpd.demo['app'])} && document.getElementById('askText').value === 'Which servers does this app talk to?'",
                   "the recipe's question did not land in the APK's Ask box")
        self.page.evaluate("{ const t = document.getElementById('askText'); t.value = ''; t.dispatchEvent(new Event('input', {bubbles: true})); }")
        # the glossary, and #~guide/words to it
        self.go("~guide/words")
        self.until("document.activeElement === document.getElementById('guide-words-title')", "#~guide/words did not go to the words")
        self.assertGreaterEqual(self.page.evaluate("document.querySelectorAll('#guidePage .gloss').length"), 30)
        self.assert_view_is_sound("Guide")

    def new_parts(self, look, theme=""):
        """Calls look(where) on each new part: the Guide (top, recipes, words), the Tools page fitted to a website with its
        fit bar and a form's Details open, a tool that does not fit, and a finding with REA's terms open."""
        self.guide_ready()
        look(f"{theme} Guide")
        for part in ("recipes", "words"):
            self.page.evaluate(f"document.getElementById('guide-{part}').scrollIntoView()")
            look(f"{theme} Guide {part}")
        self.tools_on(self.httpd.demo["website"])
        self.show_all(False)
        self.go("~tools/inspect_web_page")
        self.until("document.querySelector('#tool-inspect_web_page-body details.f-raw')", "inspect_web_page's form")
        self.page.evaluate("document.querySelectorAll('#tool-inspect_web_page-body details.raw').forEach((d) => { d.open = true; })")
        look(f"{theme} Tools fitted to a website, Details open")
        self.page.evaluate("document.querySelectorAll('#tool-inspect_web_page-body details.raw').forEach((d) => { d.open = false; })")
        self.tools_on(self.httpd.demo["app"])
        self.go("~tools/search_strings")
        self.until("!document.querySelector('#tool-search_strings-body .tl-note.unfit').hidden", "the doesn't-fit note")
        look(f"{theme} a tool that does not fit")
        self.go(self.httpd.demo["app"])
        self.until("document.querySelectorAll('#pn-findings .frow').length >= 5", "the subject's findings")
        self.open_finding(self.page.evaluate("document.querySelector('#pn-findings .frow[data-tool=procedure_pseudo_code]').dataset.key"))
        self.page.evaluate("document.querySelector('#subjectPage .fd details.ev-raw').open = true")
        look(f"{theme} a finding with REA's terms open")
        self.page.evaluate("document.querySelector('#subjectPage .fd details.ev-raw').open = false")
        self.close_finding()

    def test_52_the_new_parts_read_at_aa_in_both_themes(self):
        was = self.page.evaluate("window.studioTheme.get()")
        low, words = [], 0

        def look(where):
            nonlocal words
            self.page.pump(0.3)
            self.page.evaluate(f"({SETTLE})()")
            seen = self.page.evaluate(f"({AA})()")
            words += seen["words"]
            low.extend(f"{where}: {f}" for f in seen["found"])
        self.size(1536, 830)
        try:
            for theme in ("light", "dark"):
                self.page.evaluate(f"window.studioTheme.set({json.dumps(theme)})")
                self.new_parts(look, theme)
        finally:
            self.page.evaluate(f"window.studioTheme.set({json.dumps(was)})")
            self.size(self.browser.width, self.browser.height)
        self.assertEqual(low, [])
        self.assertGreater(words, 1000, "too few words were read for the check to mean anything")

    def test_53_focus_shows_at_every_stop_of_the_new_parts(self):
        problems = []
        self.size(1536, 830)
        try:
            self.guide_ready()
            self.until("!document.querySelector('#toasts .toast')", "an earlier note stayed on", timeout=30)
            self.page.evaluate("document.getElementById('openGuide').focus()")
            stops = self.tab_through("Guide", 90, problems)
            # (stops are told apart by their names: each recipe's Ask, Copy and Details stops, and a tool two recipes name, share theirs)
            self.assertGreater(len(set(stops)), 30, "too few stops on the Guide")
            self.tools_on(self.httpd.demo["website"])
            self.show_all(False)
            self.go("~tools/inspect_web_page")
            self.until("document.querySelector('#tool-inspect_web_page-body .tl-said')", "inspect_web_page's form")
            self.page.evaluate("document.getElementById('tlSearch').focus()")
            self.tab_through("Tools fitted", 40, problems)
            self.page.evaluate("document.querySelector('#tool-inspect_web_page-body .tl-form-title').focus()")
            self.tab_through("a tool's form", 30, problems)
            self.go(self.httpd.demo["app"])
            self.until("document.querySelectorAll('#pn-findings .frow').length >= 5", "the subject's findings")
            self.open_finding(self.page.evaluate("document.querySelector('#pn-findings .frow[data-tool=procedure_pseudo_code]').dataset.key"))
            self.page.evaluate("document.getElementById('fdTitle').focus()")
            self.tab_through("a finding", 25, problems)
            self.close_finding()
        finally:
            self.size(self.browser.width, self.browser.height)
        self.assertEqual(problems, [])

    def test_54_no_holes_in_the_new_parts_at_the_owners_widths(self):
        holes, grids = [], 0

        def look(where):
            nonlocal grids
            self.page.pump(0.4)
            seen = self.page.evaluate(f"({HOLES})()")
            grids += seen["grids"]
            holes.extend(f"{where}: {f}" for f in seen["found"])
        try:
            for width, height in ((1356, 830), (1536, 830), (1600, 900)):
                self.size(width, height)
                self.new_parts(look, str(width))
        finally:
            self.size(self.browser.width, self.browser.height)
        self.assertEqual(holes, [])
        self.assertGreaterEqual(grids, 12, "too few grids of cards were looked at for the check to mean anything")

    def test_55_the_type_scale_holds_on_the_new_parts(self):
        off, titles = [], []

        def look(where):
            seen = self.page.evaluate(f"({TYPE_SCALE})()")
            self.assertEqual(seen["body"], "14px", where)
            titles.extend(seen["titles"])
            off.extend(f"{where}: {f}" for f in seen["off"])
        self.size(1536, 830)
        try:
            self.new_parts(look)
        finally:
            self.size(self.browser.width, self.browser.height)
        self.assertEqual(off, [])
        self.assertTrue(titles and set(titles) == {"24px"}, titles)

    MADE = "[...document.querySelectorAll('#tlList .tl-tool')].filter((el) => !el.hidden && !el.closest('#tlAlso')).map((el) => el.dataset.name)"
    ALSO = "[...document.querySelectorAll('#tlAlso .tl-tool')].filter((el) => !el.hidden)"

    def test_56_the_fitted_list_puts_what_is_made_for_the_subject_first_and_folds_the_rest(self):
        """As the owner was told: "for a website, its browser tools plus a few general ones". The fitted list opens with the
        tools made for the subject (for a website, REA's browser-provider tools only; for an APK, its Android providers'),
        under "Made for this website"; the rest that fit fold under "Also works here (N)", a button that unfolds and folds
        them from the keyboard too. Show all and a search list without tiers; a link to a folded tool unfolds them."""
        demo = self.httpd.demo
        kinds = "RE.catalog().then((cat) => Object.fromEntries(cat.categories.flatMap((c) => c.tools).map((t) => [t.name, t.contract_kind])))"
        self.size(1536, 830)
        try:
            self.show_all(False)
            self.clear_search()
            self.page.evaluate("document.querySelector('#toolsPage .tl-cat[data-view=all]').click()")
            for slug, name, made_kinds in ((demo["website"], "this website", {"browser-provider"}),
                                           (demo["app"], "this APK", {"android-provider", "apktool-provider", "adb-provider", "jeb-provider", "flutter-provider"})):
                self.tools_on(slug)
                self.until("!document.getElementById('tlMadeTitle').hidden", f"{name}: no first tier")
                self.assertTrue(self.page.evaluate("document.getElementById('tlMadeTitle').textContent").startswith(f"Made for {name}"))
                of = self.page.evaluate(f"({kinds})")
                made = self.page.evaluate(self.MADE)
                self.assertTrue(made and {of[n] for n in made} <= made_kinds, f"{name}: the first tier holds {sorted({of[n] for n in made})}")
                fitted = self.page.evaluate("RE.state.subjects.find((s) => s.slug === document.getElementById('tlSubject').value).fit")
                listed = self.page.evaluate(self.LISTED)
                also = sorted(set(listed) - set(made))
                # every fitting tool of those kinds is in the first tier
                self.assertEqual([n for n in also if of[n] in made_kinds], [], f"{name}: a tool made for it was folded")
                self.assertTrue(fitted and also, (fitted, also))
                toggle = "document.getElementById('tlAlsoBtn')"
                self.assertEqual(self.page.evaluate(f"[{toggle}.textContent.trim(), {toggle}.getAttribute('aria-expanded'), {toggle}.getAttribute('aria-controls')]"),
                                 [f"Also works here ({len(also)})", "false", "tlAlso"])
                self.assertEqual(self.page.evaluate(f"{self.ALSO}.filter((el) => el.getClientRects().length > 0).length"), 0, "the folded tools show")
            # the website's first tier is exactly its browser tools
            self.tools_on(demo["website"])
            self.until(f"{self.MADE}.length > 0", "the website's first tier")
            browser = self.page.evaluate(f"({kinds}).then((of) => Object.keys(of).filter((n) => of[n] === 'browser-provider').sort())")
            self.assertEqual(sorted(self.page.evaluate(self.MADE)), browser)
            # the keyboard unfolds and folds them: Enter, then Space, focus staying on the button
            toggle = "document.getElementById('tlAlsoBtn')"
            self.page.evaluate(f"{toggle}.focus()")
            self.page.key("Enter", "Enter", 13, text="\r")
            self.until(f"{toggle}.getAttribute('aria-expanded') === 'true' && {self.ALSO}.length > 0 && {self.ALSO}.every((el) => el.getClientRects().length > 0)",
                       "Enter did not unfold the rest")
            self.assertTrue(self.page.evaluate(f"document.activeElement === {toggle}"))
            self.page.key(" ", "Space", 32, text=" ")
            self.until(f"{toggle}.getAttribute('aria-expanded') === 'false' && {self.ALSO}.every((el) => el.getClientRects().length === 0)",
                       "Space did not fold them")
            self.assertTrue(self.page.evaluate(f"document.activeElement === {toggle}"))
            # Show all, and a search: no tiers
            self.page.evaluate("document.getElementById('tlAll').click()")
            self.until(f"document.getElementById('tlMadeTitle').hidden && {toggle}.closest('.tl-tier').hidden", "Show all kept the tiers")
            self.page.evaluate("document.getElementById('tlAll').click()")
            self.until("!document.getElementById('tlMadeTitle').hidden", "the tiers did not come back")
            self.page.evaluate("{ const s = document.getElementById('tlSearch'); s.value = 'bundle'; s.dispatchEvent(new Event('input', {bubbles: true})); }")
            self.until(f"document.getElementById('tlMadeTitle').hidden && {toggle}.closest('.tl-tier').hidden", "a search kept the tiers")
            self.clear_search()
            # a link to a folded tool unfolds them, its row in view and focused
            self.go("~tools/export_web_scripts")
            self.until(f"{toggle}.getAttribute('aria-expanded') === 'true' && document.activeElement === document.querySelector('#tool-export_web_scripts .tl-toggle')",
                       "a link to a folded tool did not unfold them")
            self.page.evaluate(f"{toggle}.click()")
            self.assert_view_is_sound("Tools in tiers")
        finally:
            self.size(self.browser.width, self.browser.height)

    # ---- the first start (last: it removes every subject) ----

    def test_57_new_subject_guesses_the_kind_from_the_servers_one_list(self):
        """Typing a path in New subject picks its kind from the server's list (/api/state's kinds), the same list
        the server guesses from: a SQLite file is Other artifact, a saved IDA or Ghidra project an Analysis
        database, a GameCube DOL a program (the page had kept a list of its own that disagreed)."""
        self.go("~new")
        self.until(OPEN_DIALOG, "#~new opened no dialog")
        for path, kind in (("C:\\data\\store.sqlite", "artifact"), ("C:\\re\\app.i64", "database"),
                           ("C:\\old\\GAME.DOL", "executable"), ("C:\\data\\cache.db", "artifact")):
            self.page.evaluate("{ const p = document.getElementById('ns-path'); p.focus();"
                               f"p.value = {json.dumps(path)}; p.dispatchEvent(new Event('input', {{bubbles: true}})); }}")
            self.until(f"(document.querySelector('input[name=ns-kind]:checked') || {{}}).value === {json.dumps(kind)}",
                       f"{path} was not guessed as {kind}")
        self.escape()
        self.until(f"!{OPEN_DIALOG}", "the dialog did not close")

    def test_90_the_first_start_shows_the_kinds_a_paste_box_the_bench_and_what_leaves_the_pc(self):
        """With no subject yet: the kinds as tiles, each opening New subject with its kind; a paste box that hands New
        subject a path or an address; the bench as this PC has it (REA, Node, Claude, the backends); and what leaves the
        PC. Its words at AA in both themes, its stickers in their tiles, no holes at the owner's widths."""
        self.until("!(RE.state.job && RE.state.job.status === 'running')", "an earlier run did not end", timeout=60)
        for slug in self.page.evaluate("RE.state.subjects.map((s) => s.slug)"):
            reply = self.page.evaluate(f"RE.post('/api/remove', {{ slug: {json.dumps(slug)} }})")
            self.assertNotIn("error", reply, reply)
        self.page.evaluate("RE.refresh().then(() => { location.hash = ''; })")
        self.until("!document.getElementById('emptyPage').hidden && document.querySelectorAll('#firstKinds button[data-kind]').length === 5",
                   "the first start did not show")
        self.assert_view_is_sound("first start")
        kinds = self.page.evaluate("[...document.querySelectorAll('#firstKinds button[data-kind]')].map((b) => "
                                   "[b.dataset.kind, b.querySelector('b').textContent, !!b.querySelector('.tile img.sticker')])")
        self.assertEqual([k for k, *_ in kinds], ["executable", "archive", "artifact", "database", "website"])
        self.assertTrue(all(label and sticker for _, label, sticker in kinds), kinds)
        bench = self.page.evaluate("[document.querySelectorAll('#setupList li').length, RE.setupItems(RE.state.checks, RE.state.setup, "
                                   "RE.state.catalog).filter((i) => i.id !== 'backends').length, "
                                   "/^Backends · \\d+ of \\d+$/.test(document.querySelector('#benchBackends .lbl').textContent)]")
        self.assertEqual(bench[0], bench[1], "the first start's bench is not the setup checklist")
        self.assertTrue(bench[1] > 0 and bench[2], bench)
        self.assertIn("Anthropic", self.page.evaluate("document.querySelector('#emptyPage .honest').textContent"))
        # a kind's tile: New subject with that kind chosen
        self.page.evaluate("document.querySelector('#firstKinds button[data-kind=archive]').click()")
        self.until(f"{OPEN_DIALOG} && {OPEN_DIALOG}.querySelector('.kind-radio:checked').value === 'archive'",
                   "the archive's tile did not choose its kind")
        self.escape()
        self.until(f"!{OPEN_DIALOG}", "New subject did not close")
        # the paste box: a path, or a website's address
        for text, check in (("D:\\builds\\pocket-ledger-1.5.0-beta.apk", "document.getElementById('ns-path').value === TEXT"),
                            ("https://docs.example.com", "document.getElementById('ns-url').value === TEXT && "
                                                         f"{OPEN_DIALOG}.querySelector('.kind-radio:checked').value === 'website'")):
            self.page.evaluate(f"{{ const p = document.getElementById('firstPath'); p.value = {json.dumps(text)};"
                               " document.getElementById('emptyNew').click(); }")
            self.until(f"{OPEN_DIALOG} && " + check.replace("TEXT", json.dumps(text)), f"the paste box did not hand New subject {text}")
            self.escape()
            self.until(f"!{OPEN_DIALOG}", "New subject did not close")
        # its look: words at AA in both themes, stickers in their tiles, no holes
        was = self.page.evaluate("window.studioTheme.get()")
        found = []
        try:
            for width, height in ((1356, 830), (1536, 830), (1600, 900)):
                self.size(width, height)
                self.page.pump(0.4)
                found += [f"{width}: {f}" for f in self.page.evaluate(f"({HOLES})()")["found"]]
                found += [f"{width}: {f}" for f in self.page.evaluate(f"({TILES})()")["found"]]
                for theme in ("light", "dark"):
                    self.page.evaluate(f"window.studioTheme.set({json.dumps(theme)})")
                    self.page.pump(0.3)
                    found += [f"{width} {theme}: {f}" for f in self.page.evaluate(f"({AA})()")["found"]]
        finally:
            self.page.evaluate(f"window.studioTheme.set({json.dumps(was)})")
            self.size(self.browser.width, self.browser.height)
        self.assertEqual(found, [])

    def test_91_with_no_subject_every_tool_shows(self):
        """With no subject to fit them to, the Tools page lists every tool, and says why; its switch has nothing to do."""
        self.until("!document.getElementById('emptyPage').hidden", "the first start (no subject) is not showing")
        self.go("~tools")
        self.until("!document.getElementById('toolsPage').hidden && document.getElementById('tlAll')", "the Tools page did not open")
        total = self.page.evaluate("RE.state.catalog.count")
        self.until(f"{self.LISTED}.length === {total}", "with no subject, not every tool is listed")
        self.assertEqual(self.page.evaluate("[document.getElementById('tlAll').hidden, document.getElementById('tlFitText').textContent]"),
                         [True, f"No subject yet, so every tool shows: {total}."])

    def test_99_no_errors_along_the_way(self):
        self.assert_no_page_errors("while using the page")


if __name__ == "__main__":
    unittest.main()
