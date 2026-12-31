// This reserved origin is a local namespace. Demo links never leave the extension.
export const demoSite = 'https://demo.retroclick.invalid'
export const defaults = {
  language: 'auto',
  seconds: 120,
  mb: 128,
  quality: 'balanced',
  mode: 'auto',
  capture: 'active',
  paused: false,
  external: false,
  exclude: [] as string[],
  exceptions: [] as string[],
}
export type Prefs = typeof defaults
export type Block = {
  css?: boolean
  layer?: number
  alpha?: number
  repeat?: string
  sizing?: string
  x: number
  y: number
  w: number
  h: number
  label: string
  url?: string
  img?: string
  color: string
  bg: string
  size: number
  weight: string
  font?: string
  spacing?: string
  line?: number
  transform?: string
  italic?: string
  decoration?: string
  radius?: string
  fit?: string
  position?: string
  align?: string
  direction?: string
}
export type Surface = {
  layer?: number
  alpha?: number
  x: number
  y: number
  w: number
  h: number
  bg: string
  radius?: string
  shadow?: string
  border?: string
  gradient?: string
}
// Only numeric, computed color stops. Never replay a URL, CSS variable or external asset.
export function simpleGradient(s: string) {
  return (
    s.length <= 460 &&
    /^(linear|radial)-gradient\(/.test(s) &&
    /^[\d.,%()\s+\-]*$/.test(
      s.replace(/^(linear|radial)-gradient/, '').replace(/rgba?|deg|px/g, ''),
    )
  )
}
export type Scene = {
  surfaces?: Surface[]
  width: number
  height: number
  background: string
  blocks: Block[]
}
export type Entry = {
  emptied?: boolean
  id: number
  site: string
  tab: string
  at: number
  expires: number
  background: boolean
  closed: boolean
}
export type MissingLink = Pick<Entry, 'id' | 'site' | 'tab' | 'closed' | 'expires' | 'at'> & {
  url: string
  label: string
}
export const ask = (op: string, args: object = {}) =>
  chrome.runtime.sendMessage({ op, ...args }).catch(() => ({ error: 'offline' }))
// DOM text can contain lone UTF-16 surrogates. Native JSON accepts Unicode
// scalars only. Drop a pair that straddles the limit and repair broken input.
export function boundedText(text: string, limit: number) {
  let end = Math.min(text.length, limit)
  if (
    end < text.length &&
    /[\uD800-\uDBFF]/.test(text[end - 1]) &&
    /[\uDC00-\uDFFF]/.test(text[end])
  )
    end--
  return text.slice(0, end).replace(/[\uD800-\uDFFF]/gu, '\uFFFD')
}
export function origin(s?: string) {
  try {
    const u = new URL(s || '')
    return ['http:', 'https:'].includes(u.protocol) ? u.origin : ''
  } catch {
    return ''
  }
}
export function match(site: string) {
  const u = new URL(site)
  return u.protocol + '//' + u.hostname + '/*'
}
export function safeUrl(s: string) {
  try {
    const u = new URL(s)
    if (!origin(s) || u.password || u.username || s.length >= 1800) return false
    let decoded = s
    for (let i = 0; i < 3; i++) {
      if (
        /(token|password|signature|session|secret|authorization|authcode|access[_-]?key|reset|logout|delete|unsubscribe|checkout|payment|confirm|passwd|otp|signout|[?&#;](code|key|auth|api[_-]?key|sig|jwt|ticket|email|senha|cpf|pin|pass|pwd|state)=|[\w.+-]+@[\w.-]+\.\w+|(?:\d[ .-]?){13,})/i.test(
          decoded,
        )
      )
        return false
      if (!/%[0-9a-f]{2}/i.test(decoded)) return true
      decoded = decodeURIComponent(decoded)
    }
    return false
  } catch {
    return false
  }
}
export const sensitive =
  /(?:\b(?:banking|bank|billing|account|password|payments?|checkout|credit.card|secure|login|sign.in|auth|wallet|passwords?|pix|pagamento|financeiro|extrato|banco|senha|cartão|invoice|inbox|webmail|messages|direct|health|paciente|patient|cartao|fatura|pagamentos|pagamento|cobrança|cobranca|prontuário|prontuario|conta|transferência|transferencia|verificação|verification|2fa|mfa)\b)/i
export function paint(
  container: HTMLElement,
  scene: Scene,
  action: ((url: string) => void) | { highlight: string },
) {
  container.replaceChildren()
  const sheet = document.createElement('div')
  sheet.style.cssText =
    'position:absolute;inset:0;overflow:hidden;transform-origin:top left;font-family:system-ui;'
  sheet.style.width = scene.width + 'px'
  sheet.style.height = scene.height + 'px'
  sheet.style.backgroundColor = scene.background
  const scale = Math.min(container.clientWidth / scene.width, container.clientHeight / scene.height)
  sheet.style.transform =
    'translate(' +
    (container.clientWidth - scene.width * scale) / 2 +
    'px,' +
    (container.clientHeight - scene.height * scale) / 2 +
    'px) scale(' +
    scale +
    ')'
  for (const box of scene.surfaces || []) {
    const el = document.createElement('div')
    el.style.cssText = 'position:absolute;pointer-events:none;box-sizing:border-box;'
    Object.assign(el.style, {
      zIndex: String(box.layer || 0),
      opacity: String(box.alpha ?? 1),
      left: box.x + 'px',
      top: box.y + 'px',
      width: box.w + 'px',
      height: box.h + 'px',
      backgroundColor: box.bg,
      borderRadius: box.radius || '',
      boxShadow: box.shadow || '',
      border: box.border || '',
    })
    if (box.gradient && simpleGradient(box.gradient)) el.style.backgroundImage = box.gradient
    sheet.append(el)
  }
  const lines: HTMLElement[] = []
  // A context preview has exactly one activation control outside the sheet.
  // Mark the largest matching block so a card with several labels gets one outline.
  const interactive = typeof action === 'function'
  let highlight: HTMLElement | undefined
  let area = 0
  for (const b of scene.blocks) {
    const el = document.createElement(interactive && b.url ? 'button' : 'div')
    el.style.cssText =
      'display:block;position:absolute;overflow:hidden;padding:0;border-radius:0;min-width:0;min-height:0;border:0;text-align:left;line-height:1.2;word-break:break-word;font-family:system-ui;'
    Object.assign(el.style, {
      zIndex: String(b.layer ?? 4),
      opacity: String(b.alpha ?? 1),
      left: b.x + 'px',
      top: b.y + 'px',
      width: b.w + 'px',
      height: b.h + 'px',
      backgroundColor: b.bg,
      color: b.color,
      fontSize: b.size + 'px',
      fontWeight: b.weight,
      fontFamily: b.font || 'system-ui',
      letterSpacing: b.spacing || 'normal',
      lineHeight: b.line ? b.line + 'px' : 1.15,
      textTransform: b.transform || 'none',
      textDecorationLine: b.decoration || 'none',
      fontStyle: b.italic || 'normal',
      textAlign: b.align || 'left',
      direction: b.direction || 'ltr',
      borderRadius: b.radius || '0',
      appearance: 'none',
      whiteSpace: b.h < 1.6 * b.size ? 'nowrap' : 'normal',
      boxSizing: 'border-box',
      margin: '0',
    })
    if (b.img?.startsWith('data:image/jpeg;base64,')) {
      if (b.css) {
        if (!/^data:image\/jpeg;base64,[A-Za-z0-9+/]+=*$/.test(b.img)) continue
        el.style.pointerEvents = 'none'
        el.style.backgroundImage = 'url("' + b.img + '")'
        el.style.backgroundSize = b.sizing || 'cover'
        el.style.backgroundPosition = b.position || 'center'
        el.style.backgroundRepeat = b.repeat || 'no-repeat'
        sheet.append(el)
        continue
      }
      const img = document.createElement('img')
      img.src = b.img
      img.alt = b.label
      img.style.cssText =
        'width:100%;height:100%;object-fit:contain;display:block;pointer-events:none'
      img.style.objectFit = b.fit || 'contain'
      img.style.objectPosition = b.position || '50% 50%'
      el.append(img)
    } else {
      if (b.fit) {
        Object.assign(el.style, {
          display: 'grid',
          placeItems: 'center',
          textAlign: 'center',
          font: '500 13px/1.35 system-ui',
          backgroundColor: 'rgba(128,128,128,0.09)',
          padding: '4px',
        })
      }
      el.textContent = b.label
      if (!b.fit && el.style.whiteSpace === 'nowrap' && b.w > 12) lines.push(el)
    }
    if (!interactive && b.url === action.highlight && b.w * b.h > area) {
      highlight = el
      area = b.w * b.h
    }
    if (b.url && interactive) {
      el.style.cursor = 'pointer'
      el.title = (b.label || 'Abrir link') + '\n' + b.url
      el.setAttribute('aria-label', (b.label || 'Abrir link') + ' · ' + new URL(b.url).host)
      el.onmouseenter = () => (el.style.outline = '3px solid #6852ed')
      el.onmouseleave = () => (el.style.outline = '')
      el.onclick = (e) => {
        if (e.isTrusted) action(b.url!)
      }
    }
    sheet.append(el)
  }
  if (highlight) {
    const stroke = Math.max(2, Math.ceil(2 / scale))
    highlight.style.outline = stroke + 'px solid #8cfbd1'
    highlight.style.outlineOffset = '-' + stroke + 'px'
    highlight.style.boxShadow = '0 0 0 ' + stroke + 'px #142f2a'
  }
  container.append(sheet)
  // Web fonts available in the original document can be missing in the popup.
  // Measure once after layout, then fit only overflowing single lines.
  const fits = lines.map((el) => [el, el.clientWidth, el.scrollWidth] as const)
  for (const [el, width, actual] of fits) {
    if (width && actual > width + 1) {
      el.style.transformOrigin = 'left center'
      el.style.width = actual + 1 + 'px'
      el.style.transform = 'scaleX(' + width / (actual + 1) + ')'
    }
  }
}
