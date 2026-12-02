// Mimics the backend's export pipeline (backend PLAN §9: chem.py + Pandoc) closely
// enough for the Preview modal and the downloaded mock files. The real backend
// produces this HTML (and the .docx files) itself.
import type { Paper } from '@/lib/types'
import { styleLabel } from '@/lib/utils'
import { findAnswerFor, getQuestion } from './db'

const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

function chem(inner: string) {
  return esc(inner)
    .replace(/&lt;=&gt;/g, '⇌')
    .replace(/-&gt;\[([^\]]*)\]/g, (_, c) => `<span style="white-space:nowrap"> —${c.replace(/\^/g, '')}→ </span>`)
    .replace(/-&gt;/g, '→')
    .replace(/\^\{([^}]*)\}|\^([0-9]*[+-])/g, (_, a, b) => `<sup>${a ?? b}</sup>`)
    .replace(/([A-Za-z)\]])(\d+)/g, '$1<sub>$2</sub>')
    .replace(/ v(?=\s|$)/g, '↓')
    .replace(/ \^(?=\s|$)/g, '↑')
    .replace(/\\bond\{[^}]*\}/g, '···')
}

function math(inner: string) {
  // \ce{} parts go through chem() on the raw text; the rest is escaped once here.
  return inner
    .split(/(\\ce\{(?:[^{}]|\{[^{}]*\})*\})/g)
    .map((part) => (part.startsWith('\\ce{') ? chem(part.slice(4, -1)) : mathPart(part)))
    .join('')
}

function mathPart(raw: string) {
  return esc(raw)
    .replace(/\\d?frac\{([^}]*)\}\{([^}]*)\}/g, '($1)/($2)')
    .replace(/\\circ/g, '°')
    .replace(/\\Lambda/g, 'Λ')
    .replace(/\\lambda/g, 'λ')
    .replace(/\\nu/g, 'ν')
    .replace(/\\Delta/g, 'Δ')
    .replace(/\\log/g, 'log')
    .replace(/\\times/g, '×')
    .replace(/\\mathbf\{([^}]*)\}/g, '<b>$1</b>')
    .replace(/\\text\{([^}]*)\}/g, '$1')
    .replace(/\\ /g, ' ')
    .replace(/_\{([^}]*)\}|_(\w)/g, (_, a, b) => `<sub>${a ?? b}</sub>`)
    .replace(/\^\{([^}]*)\}|\^(\w)/g, (_, a, b) => `<sup>${a ?? b}</sup>`)
    .replace(/[{}]/g, '')
}

function inline(s: string) {
  const parts: string[] = []
  const re = /\$\$([\s\S]+?)\$\$|\$([^$]+)\$|\\ce\{((?:[^{}]|\{[^{}]*\})*)\}|!\[[^\]]*\]\(([^)]+)\)|\*\*([^*]+)\*\*|\*([^*]+)\*/g
  let last = 0
  let m: RegExpExecArray | null
  while ((m = re.exec(s))) {
    parts.push(esc(s.slice(last, m.index)))
    if (m[1]) parts.push(`<div style="text-align:center;margin:.4em 0">${math(m[1])}</div>`)
    else if (m[2]) parts.push(`<i>${math(m[2])}</i>`)
    else if (m[3]) parts.push(chem(m[3]))
    else if (m[4]) parts.push(`<img src="${esc(m[4])}" style="max-width:320px">`)
    else if (m[5]) parts.push(`<b>${inline(m[5])}</b>`)
    else if (m[6]) parts.push(`<i>${inline(m[6])}</i>`)
    last = re.lastIndex
  }
  parts.push(esc(s.slice(last)))
  return parts.join('')
}

export function mdToHtml(md: string) {
  const out: string[] = []
  let list: 'ol' | 'ul' | null = null
  const close = () => {
    if (list) out.push(`</${list}>`)
    list = null
  }
  for (const block of md.split(/\n{2,}/)) {
    for (const line of block.split('\n')) {
      const ol = line.match(/^\s*\d+\.\s+(.*)/)
      const ul = line.match(/^\s*[-*]\s+(.*)/)
      if (ol || ul) {
        const kind = ol ? 'ol' : 'ul'
        if (list !== kind) {
          close()
          out.push(`<${kind}>`)
          list = kind
        }
        out.push(`<li>${inline((ol ?? ul)![1])}`)
      } else if (list && /^\s{2,}/.test(line)) {
        out.push(`<br>${inline(line.trim())}`)
      } else {
        close()
        if (line.trim()) out.push(`<p>${inline(line)}</p>`)
      }
    }
    close()
  }
  return out.join('')
}

const block = (style: string, html: string) => `<div data-custom-style="${style}">\n${html}\n</div>`

/** Like the backend's preview: one `data-custom-style` block per Question, Answer Style and Answer. */
export function renderPaper(p: Paper, withAnswers: boolean) {
  let n = 0
  return p.items
    .map((it) => {
      const q = getQuestion(it.questionId)
      if (!q) return ''
      n++
      const body = mdToHtml(q.body)
      const out = [block('CC Question', body.startsWith('<p>') ? body.replace('<p>', `<p>${n}. `) : `<p>${n}.</p>${body}`)]
      const a = withAnswers && findAnswerFor(q, it.answerStyle, it.customStyleName)
      if (a) {
        const label = it.answerStyle === 'custom' ? `Custom: ${it.customStyleName}` : styleLabel(it.answerStyle)
        out.push(block('CC Answer Style', `<p>Answer (${esc(label)})</p>`), block('CC Answer', mdToHtml(a.body)))
      }
      return out.join('\n')
    })
    .join('\n')
}

export function wordFile(title: string, subtitle: string, bodyHtml: string) {
  return `<html xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:w="urn:schemas-microsoft-com:office:word">
<head><meta charset="utf-8"><title>${esc(title)}</title>
<style>body{font-family:Georgia,serif;line-height:1.5;margin:2cm}h1{text-align:center;font-size:18pt}.sub{text-align:center;color:#555}
[data-custom-style="CC Question"]{margin-top:1em}[data-custom-style="CC Answer Style"]{font:9pt Arial;color:#777;text-transform:uppercase}
[data-custom-style="CC Answer"]{margin-left:1em;border-left:2px solid #ccc;padding-left:.8em}</style>
</head><body><h1>${esc(title)}</h1><p class="sub">${esc(subtitle)}</p>${bodyHtml}</body></html>`
}
