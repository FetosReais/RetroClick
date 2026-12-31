import { translator } from './lang'
import {
  ask,
  boundedText,
  demoSite,
  Block,
  Scene,
  Surface,
  simpleGradient,
  sensitive,
  safeUrl,
  paint,
  Entry,
} from './shared'
const context = globalThis as typeof globalThis & { rcWake?: () => void }
if (context.rcWake) context.rcWake()
else start()
function start() {
  const demo = location.href === chrome.runtime.getURL('try.html')
  let t = translator()
  let ready = false
  const notifyDemo = (state: string) => {
    if (demo) window.dispatchEvent(new CustomEvent('retroclick-state', { detail: state }))
  }
  if (demo)
    document.getElementById('rewind')?.addEventListener('click', (e) => {
      if (e.isTrusted) void show(1)
    })
  let dirty = true,
    loading = false,
    waitingForChange = false,
    overlay: HTMLElement | null = null,
    stopped = false,
    dormant = false,
    timer = 0,
    due = 0,
    lastAttempt = 0,
    expiryTimer = 0,
    wake = 0,
    clearEpoch = 0
  let entries: Entry[] = [],
    index = 0,
    version = 0,
    expires = 0
  function schedule(delay: number) {
    if (stopped || dormant || overlay) return
    const next = Date.now() + delay
    if (timer && due <= next) return
    clearTimeout(timer)
    due = next
    timer = window.setTimeout(() => {
      timer = 0
      void capture()
    }, delay)
  }
  const invalidate = () => {
    waitingForChange = false
    dirty = true
    schedule(Math.max(70, lastAttempt + (document.hidden ? 850 : 380) - Date.now()))
  }
  context.rcWake = activate
  function activate() {
    wake++
    dormant = false
    observe()
    invalidate()
  }
  // Inserting or removing our own preview must not trigger a new capture after clearing.
  const previews = new WeakSet<Node>()
  const observer = new MutationObserver((records) => {
    if (
      records.some((r) => {
        if (r.type !== 'attributes') {
          const el = r.target instanceof Element ? r.target : r.target.parentElement
          if (el?.closest('[hidden],script') && !el.closest('style')) return false
        }
        return (
          r.type !== 'childList' ||
          [...r.addedNodes, ...r.removedNodes].some((n) => !previews.has(n))
        )
      })
    )
      invalidate()
  })
  function observe() {
    observer.observe(document.documentElement, {
      subtree: true,
      childList: true,
      characterData: true,
      attributes: true,
      attributeFilter: [
        'href',
        'src',
        'srcset',
        'alt',
        'sizes',
        'hidden',
        'style',
        'class',
        'open',
        'type',
        'autocomplete',
        'aria-modal',
        'aria-hidden',
        'data-private',
        'data-rc-private',
        'data-sensitive',
      ],
    })
  }
  observe()
  window.addEventListener('pageshow', activate)
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) activate()
    else invalidate()
  })
  for (const e of ['resize', 'scroll', 'load'])
    window.addEventListener(e, invalidate, { capture: true, passive: true })
  // A hero or heading can fade in without another DOM mutation.
  // Recheck once after initial layout and on visible animation completion.
  const settled = () => {
    if (!waitingForChange && !document.hidden && !dormant && !overlay) invalidate()
  }
  window.addEventListener(
    'transitionend',
    (event) => {
      if (event.propertyName === 'opacity' || event.propertyName === 'visibility') settled()
    },
    true,
  )
  window.addEventListener('animationend', settled, true)
  document.fonts.addEventListener('loadingdone', settled)
  const initialLayout = () => {
    const epoch = clearEpoch
    window.setTimeout(() => {
      if (clearEpoch === epoch && !waitingForChange && !dormant && !overlay) invalidate()
    }, 1600)
  }
  if (document.readyState === 'complete') initialLayout()
  else window.addEventListener('load', initialLayout, { once: true })
  const restricted =
    'input,textarea,select,option,form,[contenteditable]:not([contenteditable="false"]),[role="textbox"],[aria-hidden="true"],[data-private],[data-rc-private],dialog,[role=dialog],[aria-modal=true],script,style,noscript,iframe,canvas,video,audio,svg'
  const secret = (s: string) =>
    sensitive.test(s) || /(?:\d[\s.-]?){9,}|[\w.+-]+@[\w.-]+\.\w+|[a-z0-9_-]{32,}/i.test(s)
  let recovery: AbortController | undefined
  const failed = new WeakMap<Element, string>()
  // Short, bounded reuse within this document only. Never save source URLs to the scene.
  const cache = new Map<Element, { src: string; quality: string; uri: string; until: number }>()
  let cacheTimer = 0
  let previous = '',
    previousAt = 0
  const tainted = new WeakMap<HTMLImageElement, string>()
  function flush() {
    clearTimeout(cacheTimer)
    cache.clear()
  }
  window.addEventListener('pagehide', () => {
    recovery?.abort()
    flush()
  })
  function remember(owner: Element, src: string, quality: string, uri: string) {
    if (!cache.size) cacheTimer = window.setTimeout(flush, 8000)
    cache.set(owner, { src, quality, uri, until: Date.now() + 8000 })
    let used = 0
    for (const entry of cache.values()) used += entry.uri.length
    while (used > 280000 || cache.size > 18) {
      const first = cache.keys().next().value!
      used -= cache.get(first)!.uri.length
      cache.delete(first)
    }
  }
  function cached(owner: Element, src: string, quality: string) {
    const v = cache.get(owner)
    return v && v.until > Date.now() && v.src === src && v.quality === quality ? v.uri : undefined
  }
  window.addEventListener(
    'load',
    (e) => {
      if (e.target instanceof HTMLImageElement) {
        cache.delete(e.target)
        failed.delete(e.target)
        tainted.delete(e.target)
      }
    },
    true,
  )

  type Candidate = { owner: Element; img?: HTMLImageElement; src: string; block: Block }
  async function recover(queue: Candidate[], quality: string, remaining: number) {
    const controller = new AbortController()
    recovery = controller
    const { signal } = controller
    const timeout = setTimeout(() => controller.abort(), 1400)
    async function worker() {
      while (queue.length && !signal.aborted && remaining > 3000) {
        const { owner, img, src, block } = queue.shift()!
        if ((img && img.currentSrc !== src) || !owner.isConnected) continue
        const preset =
          quality === 'balanced' && block.w > 680 && block.layer === 1 ? 'wide' : quality
        const prior = cached(owner, src, preset)
        if (prior) {
          if (prior.length <= remaining) {
            block.img = prior
            remaining -= prior.length
          }
          continue
        }
        try {
          const response = await fetch(src, {
            mode: 'cors',
            credentials: 'omit',
            referrerPolicy: 'no-referrer',
            redirect: 'error',
            cache: 'force-cache',
            signal,
          })
          const mime = response.headers.get('content-type')?.split(';')[0].trim() || ''
          const limit = 4194304
          if (
            !response.ok ||
            (response.type !== 'cors' &&
              !(
                block.css &&
                response.type === 'basic' &&
                new URL(src).origin === location.origin
              )) ||
            !/^image\/(jpeg|webp|png|avif)$/i.test(mime) ||
            Number(response.headers.get('content-length')) > limit ||
            !response.body
          ) {
            void response.body?.cancel()
            throw Error()
          }
          const reader = response.body.getReader()
          const parts: BlobPart[] = []
          let bytes = 0
          for (;;) {
            const { done, value } = await reader.read()
            if (done) break
            bytes += value.byteLength
            if (bytes > limit) {
              void reader.cancel()
              throw Error()
            }
            parts.push(value)
          }
          if (signal.aborted) return
          const local = URL.createObjectURL(new Blob(parts, { type: mime }))
          const bitmap = new Image()
          try {
            bitmap.src = local
            await bitmap.decode()
            if (
              signal.aborted ||
              (img && img.currentSrc !== src) ||
              !owner.isConnected ||
              bitmap.width * bitmap.height > 16777216 ||
              (img &&
                Math.abs(bitmap.width / bitmap.height - img.naturalWidth / img.naturalHeight) >
                  0.02)
            )
              continue
            const uri = encode(bitmap, img || bitmap, preset)
            if (!/no-store|private/i.test(response.headers.get('cache-control') || ''))
              remember(owner, src, preset, uri)
            if (uri.length <= remaining) {
              block.img = uri
              remaining -= uri.length
            }
          } finally {
            URL.revokeObjectURL(local)
          }
        } catch {
          if (!signal.aborted) failed.set(owner, src)
        }
      }
    }
    try {
      await Promise.all([worker(), worker(), worker()])
    } finally {
      clearTimeout(timeout)
      recovery = undefined
    }
  }
  function encode(source: CanvasImageSource, img: HTMLImageElement, quality: string) {
    const scale =
      quality === 'fast' ? 144 : quality === 'max' ? 800 : quality === 'wide' ? 720 : 400
    const canvas = document.createElement('canvas')
    const ratio = Math.min(1, scale / Math.max(img.naturalWidth, img.naturalHeight))
    canvas.width = Math.max(1, Math.round(img.naturalWidth * ratio))
    canvas.height = Math.max(1, Math.round(img.naturalHeight * ratio))
    canvas.getContext('2d')!.drawImage(source, 0, 0, canvas.width, canvas.height)
    return canvas.toDataURL(
      'image/jpeg',
      quality === 'max' ? 0.93 : quality === 'fast' ? 0.55 : 0.78,
    )
  }
  async function snapshot(quality: string, external: boolean): Promise<Scene | null> {
    if ((!demo && !safeUrl(location.href)) || sensitive.test(document.title)) return null
    if (
      document.querySelector(
        'input[type=password i],input[autocomplete*="cc-" i],input[autocomplete*="one-time-code" i],iframe[src*="payment" i],iframe[src*="checkout" i],iframe[src*="stripe" i],iframe[src*="paypal" i],dialog[open]',
      )
    )
      return null
    // Dormant menu templates are common. Never relax the sensitive-field gate above.
    for (const el of document.querySelectorAll('[aria-modal="true"],[role="dialog"]')) {
      if (
        getComputedStyle(el).display === 'contents' ||
        !el.checkVisibility ||
        el.checkVisibility({ checkVisibilityCSS: true, checkOpacity: true })
      )
        return null
    }
    const width = innerWidth,
      height = innerHeight,
      blocks: Block[] = []
    const surfaces: Surface[] = []
    const painted = new Set<Element>()
    const layers = new Map<Element, number>()
    function layer(el: Element, depth = 0): number {
      if (depth > 48) return 0
      if (el === document.body || el === document.documentElement) return 0
      const known = layers.get(el)
      if (known !== undefined) return known
      const st = getComputedStyle(el)
      const raised = st.position === 'fixed' || st.position === 'sticky'
      const z = raised ? 6 : el.parentElement ? layer(el.parentElement, depth + 1) : 0
      layers.set(el, z)
      return z
    }
    const queue: Candidate[] = []
    const backgrounds: Candidate[] = []
    const seenCss = new Set<Element>()
    function backdrop(el: Element, st: CSSStyleDeclaration, r: DOMRect) {
      if (
        !external ||
        location.protocol !== 'https:' ||
        seenCss.has(el) ||
        backgrounds.length >= 6 ||
        r.width < 48 ||
        r.height < 40 ||
        r.bottom <= 0 ||
        r.right <= 0 ||
        r.top >= height ||
        r.left >= width ||
        el.closest(
          restricted +
            ', [hidden],[data-sensitive],[autocomplete],[aria-autocomplete],[role=searchbox]',
        )
      )
        return
      seenCss.add(el)
      const src = /^url\("([^"]+)"\)$/.exec(st.backgroundImage)?.[1]
      if (
        !src?.startsWith('https://') ||
        !safeUrl(src) ||
        sensitive.test(src) ||
        failed.get(el) === src ||
        !performance.getEntriesByName(src, 'resource').length ||
        !el.checkVisibility?.({ checkOpacity: true, checkVisibilityCSS: true })
      )
        return
      const block: Block = {
        css: true,
        label: '',
        x: r.x,
        y: r.y,
        w: r.width,
        h: r.height,
        layer: layer(el) + 1,
        bg: 'transparent',
        color: 'transparent',
        size: 0,
        weight: '400',
        alpha: Number(st.opacity),
        radius: st.borderRadius,
        position: st.backgroundPosition,
        sizing: st.backgroundSize,
        repeat: st.backgroundRepeat,
      }
      backgrounds.push({ owner: el, src, block })
    }
    // Only accept decoration behind transparent layers, never collect hidden text or links.
    const excluded =
      restricted + ', [hidden],[data-sensitive],[autocomplete],[aria-autocomplete],[role=searchbox]'
    function transparent(el: Element) {
      if (el.closest(excluded) || el.matches('img,object,embed')) return false
      const st = getComputedStyle(el)
      return (
        st.backgroundColor === 'rgba(0, 0, 0, 0)' &&
        (st.backgroundImage === 'none' ||
          (simpleGradient(st.backgroundImage) && st.backgroundImage.includes('rgba(')))
      )
    }
    const shades = new Set<Element>()
    function behind(img: HTMLImageElement, r: DOMRect) {
      if (
        r.width < 180 ||
        r.height < 90 ||
        (getComputedStyle(img).position !== 'absolute' &&
          (!img.parentElement || getComputedStyle(img.parentElement).position !== 'absolute'))
      )
        return false
      const stack = document.elementsFromPoint(
        (Math.max(0, r.left) + Math.min(width, r.right)) / 2,
        (Math.max(0, r.top) + Math.min(height, r.bottom)) / 2,
      )
      const i = stack.indexOf(img)
      if (i < 1 || i > 8) return false
      const over = stack.slice(0, i)
      if (!over.every(transparent)) return false
      for (const el of over)
        if (simpleGradient(getComputedStyle(el).backgroundImage)) shades.add(el)
      return true
    }
    function decorate(el: Element, level = 0) {
      if (
        el === document.body ||
        el === document.documentElement ||
        painted.has(el) ||
        level >= 9 ||
        surfaces.length >= 150
      )
        return
      painted.add(el)
      if (el.parentElement) decorate(el.parentElement, level + 1)
      const st = getComputedStyle(el)
      const bg = st.backgroundColor,
        border = st.border,
        shadow = st.boxShadow
      const gradient = simpleGradient(st.backgroundImage) ? st.backgroundImage : undefined
      const hasBorder =
        !!border && st.borderTopStyle !== 'none' && parseFloat(st.borderTopWidth) > 0
      if (st.backgroundImage.startsWith('url(')) backdrop(el, st, el.getBoundingClientRect())
      if (!gradient && bg === 'rgba(0, 0, 0, 0)' && !hasBorder && shadow === 'none') return
      const r = el.getBoundingClientRect()
      if (!r.width || !r.height || r.width > width * 5 || r.height > height * 8) return
      surfaces.push({
        layer: layer(el) + (gradient && st.position === 'absolute' ? 2 : 0),
        alpha: Number(st.opacity),
        x: r.x,
        y: r.y,
        w: r.width,
        h: r.height,
        bg,
        gradient,
        radius: st.borderRadius === '0px' ? undefined : st.borderRadius,
        border: hasBorder ? border : undefined,
        shadow: shadow === 'none' || shadow.length > 240 ? undefined : shadow,
      })
    }
    // Sample stacks, including decorative siblings with no text nodes.
    for (const fx of [0.18, 0.5, 0.82])
      for (const fy of [0.18, 0.48, 0.8]) {
        for (const el of document.elementsFromPoint(width * fx, height * fy).slice(0, 10)) {
          if (el.closest(excluded)) break
          const st = getComputedStyle(el)
          if (st.backgroundImage.startsWith('url(')) backdrop(el, st, el.getBoundingClientRect())
          if (simpleGradient(st.backgroundImage) && st.position === 'absolute') shades.add(el)
          if (!transparent(el)) break
        }
      }
    let remaining = 540000
    const walker = document.createTreeWalker(
      document.body,
      NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT,
    )
    const range = document.createRange()
    for (let i = 0; i < 16000 && blocks.length < 400; i++) {
      const node = walker.nextNode()
      if (!node) break
      const img = node instanceof HTMLImageElement ? node : null
      if (!img && node.nodeType !== Node.TEXT_NODE) continue
      const el = img || node.parentElement
      if (!el) continue
      const raw = (img ? img.alt : node.textContent || '').trim().replace(/\s+/g, ' ')
      if ((!raw && !img) || secret(raw)) continue
      const label = boundedText(raw, 360)

      range.selectNodeContents(node)
      const r = img ? img.getBoundingClientRect() : range.getBoundingClientRect()
      if (
        r.width < 3 ||
        r.height < 3 ||
        r.bottom <= 0 ||
        r.top >= height ||
        r.left >= width ||
        r.right <= 0
      )
        continue
      if (el.closest(excluded)) continue
      const hit = document.elementFromPoint(
        (Math.max(0, r.left) + Math.min(width, r.right)) / 2,
        (Math.max(0, r.top) + Math.min(height, r.bottom)) / 2,
      )
      if (!hit) continue
      const under = !el.contains(hit) && !hit.contains(el)
      if (under && (!img || !behind(img, r))) continue
      const style = getComputedStyle(el)
      if (style.visibility !== 'visible' || Number(style.opacity) === 0) continue
      const link = el.closest<HTMLAnchorElement>('a[href]')
      const destination = demo && link ? demoSite + '/' + link.hash.slice(1) : link?.href
      if (link && (!destination || !safeUrl(destination) || link.hasAttribute('download'))) continue
      if (img && /^https?:/i.test(img.currentSrc) && !safeUrl(img.currentSrc)) continue
      if (
        el.closest('[hidden]') ||
        (el.checkVisibility &&
          !el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }))
      )
        continue
      if (!under) decorate(el)
      const size = parseFloat(style.fontSize)
      const rects = img ? null : range.getClientRects()
      const multi = !!rects && rects.length > 1
      const line = multi ? Math.max(rects[0].height, rects[1].y - rects[0].y) : r.height
      const leading = multi ? (line - rects![0].height) / 2 : 0
      const b: Block = {
        layer: layer(el) + (under ? 1 : 4),
        alpha: Number(style.opacity),
        x: r.x,
        y: r.y - leading,
        w: r.width + (img ? 0 : 0.5),
        h: r.height + 2 * leading,
        label: label || t('Image unavailable', 'Imagem indisponível'),
        color: style.color,
        bg: 'transparent',
        size,
        weight: style.fontWeight,
        font: style.fontFamily,
        spacing: style.letterSpacing,
        line,
        transform: style.textTransform === 'none' ? undefined : style.textTransform,
        italic: style.fontStyle === 'normal' ? undefined : style.fontStyle,
        decoration: style.textDecorationLine === 'none' ? undefined : style.textDecorationLine,
        align: multi ? style.textAlign : undefined,
        direction: style.direction === 'rtl' ? 'rtl' : undefined,
      }
      if (img) {
        b.fit = style.objectFit
        b.position = style.objectPosition
        b.radius = style.borderRadius
      }
      if (link && !under) b.url = destination
      if (img && img.complete && img.naturalWidth && remaining > 3000) {
        try {
          const src = img.currentSrc
          const preset = under && r.width > 680 && quality === 'balanced' ? 'wide' : quality
          let uri = cached(img, src, preset)
          if (!uri) {
            if (src && tainted.get(img) === src) throw new Error()
            uri = encode(img, img, preset)
            if (/^https?:/.test(src) && /\.jpe?g(?:$|[?#])/i.test(src))
              remember(img, src, preset, uri)
          }
          if (uri.length <= remaining) {
            b.img = uri
            remaining -= uri.length
          }
        } catch (error) {
          const src = img.currentSrc
          if (error instanceof DOMException && error.name === 'SecurityError') tainted.set(img, src)
          if (
            external &&
            location.protocol === 'https:' &&
            src.startsWith('https://') &&
            safeUrl(src) &&
            !sensitive.test(src) &&
            new URL(src).origin !== location.origin &&
            img.crossOrigin !== 'use-credentials' &&
            failed.get(img) !== src &&
            queue.length < 18 &&
            r.width >= 24 &&
            r.height >= 24 &&
            img.naturalWidth * img.naturalHeight <= 16777216
          )
            queue.push({ owner: img, img, src, block: b })
        }
      }
      if (under) b.label = ''
      blocks.push(b)
    }
    const bg = getComputedStyle(document.body).backgroundColor
    const root = getComputedStyle(document.documentElement)
    const body = getComputedStyle(document.body)
    const gradient = [body, root].find((s) => simpleGradient(s.backgroundImage))?.backgroundImage
    if (gradient) surfaces.unshift({ x: 0, y: 0, w: width, h: height, bg: 'transparent', gradient })
    const background = [bg, root.backgroundColor].find((c) => c !== 'rgba(0, 0, 0, 0)') || 'white'
    queue.push(...backgrounds.slice(0, 18 - queue.length))
    if (queue.length) await recover(queue, quality, remaining)
    for (const { block } of backgrounds) if (block.img) blocks.push(block)
    // A dark scrim without its photograph can hide the whole page.
    for (const el of shades) {
      if (!el.isConnected || el.closest(excluded)) continue
      const r = el.getBoundingClientRect()
      if (
        blocks.some(
          (b) =>
            b.img &&
            (b.layer === 1 || b.layer === 7) &&
            b.x <= r.x + r.width / 2 &&
            b.x + b.w >= r.x + r.width / 2 &&
            b.y <= r.y + r.height / 2 &&
            b.y + b.h >= r.y + r.height / 2,
        )
      )
        decorate(el, 8)
    }
    for (let i = blocks.length - 1; i >= 0; i--)
      if (!blocks[i].label && !blocks[i].img) blocks.splice(i, 1)
    return { width, height, blocks, surfaces, background }
  }
  async function capture() {
    if (stopped || dormant || overlay || loading) return
    if (!document.body) {
      schedule(550)
      return
    }
    lastAttempt = Date.now()
    if (!chrome.runtime.id) {
      stopped = true
      observer.disconnect()
      return
    }
    loading = true
    const startWake = wake
    let delay = 15000
    try {
      const epoch = clearEpoch,
        gate = await ask('gate')
      if (overlay || epoch !== clearEpoch || startWake !== wake) return
      t = translator(gate.language)
      if (!gate.enabled) {
        ready = false
        notifyDemo(gate.error ? 'offline' : 'paused')
        if (gate.sleep || gate.error === 'denied') {
          dormant = true
          observer.disconnect()
        } else delay = gate.error ? 4000 : 1500
        dirty = false
        return
      }
      delay = gate.renew || 15000
      dirty = false
      const at = Date.now(),
        scene = await snapshot(gate.quality, gate.external)
      if (epoch !== clearEpoch || startWake !== wake || overlay || !scene) return
      // null means capture was forbidden. A permitted empty viewport hides
      // the preceding links without storing a blank frame or page details.
      if (!scene.blocks.length) {
        if (previous === 'empty') return
        const result = await ask('empty', { at, epoch: gate.epoch })
        if (epoch !== clearEpoch || startWake !== wake) return
        if (result.ok) {
          previous = 'empty'
          ready = !!result.history
        } else if (result.error === 'busy') dirty = true
        return
      }
      // Suppress identical submissions without retaining a second copy of the scene.
      let fingerprint = ''
      if (crypto.subtle) {
        const bytes = new TextEncoder().encode(JSON.stringify(scene))
        const digest = await crypto.subtle.digest('SHA-256', bytes)
        if (epoch !== clearEpoch || startWake !== wake || overlay) return
        fingerprint = String.fromCharCode(...new Uint8Array(digest))
        if (fingerprint === previous && at - previousAt < delay * 0.75) {
          delay = Math.max(500, delay - (at - previousAt))
          return
        }
      }
      const response = await ask('put', { at, scene, epoch: gate.epoch })
      if (epoch !== clearEpoch) return
      if (!response.ok) dirty = true
      else if (startWake === wake) {
        previous = fingerprint
        previousAt = at
        ready = true
        notifyDemo('captured')
      }
    } finally {
      loading = false
      if (!stopped && !dormant && !waitingForChange)
        schedule(dirty ? (document.hidden ? 850 : 380) : delay)
    }
  }
  void capture()
  function close() {
    version++
    clearTimeout(expiryTimer)
    const visible = !!overlay
    overlay?.remove()
    overlay = null
    entries = []
    expires = 0
    if (visible) invalidate()
  }
  async function show(delta: number) {
    const v = ++version
    if (!overlay) {
      const res = await ask('list')
      if (v !== version || !res.items?.length) return
      entries = res.items
      index = entries[0].emptied ? 0 : Math.min(1, entries.length - 1)
    } else index = Math.max(0, Math.min(entries.length - 1, index + delta))
    let item = entries[index]
    let res = await ask('seek', { id: item.id })
    if (v !== version) return
    // Fonts and image decoding can generate multiple frames of one edition.
    // In the guided demo, the first rewind should cross the edition boundary.
    if (demo && !overlay) {
      const feature = document.querySelector<HTMLAnchorElement>('#feature')
      const current = demoSite + '/' + feature?.hash.slice(1)
      while (
        index + 1 < entries.length &&
        res.scene?.blocks.some((block: Block) => block.url === current)
      ) {
        item = entries[++index]
        res = await ask('seek', { id: item.id })
        if (v !== version) return
      }
    }
    if (!res.scene) {
      close()
      return
    }
    expires = res.expires
    clearTimeout(expiryTimer)
    expiryTimer = window.setTimeout(close, Math.max(0, expires - Date.now()))
    overlay?.remove()
    overlay = document.createElement('div')
    previews.add(overlay)
    overlay.style.cssText =
      'all:initial!important;position:fixed!important;inset:0!important;z-index:2147483647!important;display:block!important;background:#15141c!important'
    const shadow = overlay.attachShadow({ mode: 'closed' })
    const view = document.createElement('div')
    view.style.cssText = 'position:absolute;inset:0;overflow:hidden'
    const badge = document.createElement('div')
    badge.style.cssText =
      'position:absolute;left:50%;transform:translateX(-50%);bottom:18px;background:#201e2d;color:white;padding:10px 20px;border-radius:24px;font:600 14px system-ui;pointer-events:none;white-space:nowrap'
    badge.textContent =
      '↶  RetroClick  ·  −' +
      Math.ceil((Date.now() - item.at) / 1000) +
      ' s  ·  ' +
      (demo ? t('Practice feed', 'Feed de teste') : item.site) +
      '  ·  ' +
      (index + 1) +
      ' / ' +
      entries.length +
      t('  ·  Esc to close', '  ·  Esc para sair')
    shadow.append(view, badge)
    document.documentElement.append(overlay)
    paint(view, res.scene, (url) => {
      void ask('open', { id: item.id, url })
      close()
    })
  }
  let last = 0
  window.addEventListener(
    'wheel',
    (e) => {
      if (
        !e.isTrusted ||
        !e.altKey ||
        !e.deltaY ||
        stopped ||
        !chrome.runtime.id ||
        !ready ||
        dormant
      )
        return
      e.preventDefault()
      if (Date.now() - last < 130) return
      last = Date.now()
      void show(e.deltaY < 0 ? 1 : -1)
    },
    { capture: true, passive: false },
  )
  window.addEventListener(
    'keyup',
    (e) => {
      if (e.key === 'Alt' || e.key === 'Escape') close()
    },
    { capture: true },
  )
  window.addEventListener('blur', close)
  chrome.runtime.onMessage.addListener((m) => {
    if (m.op === 'resume' || m.op === 'purge') {
      recovery?.abort()
      flush()
      previous = ''
    }
    if (m.op === 'resume') activate()
    if (m.op === 'purge') {
      clearEpoch++
      ready = false
      close()
      dirty = false
      clearTimeout(timer)
      timer = 0
      waitingForChange = true
    }
  })
}
