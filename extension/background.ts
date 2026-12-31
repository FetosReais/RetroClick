import {
  demoSite,
  boundedText,
  defaults,
  origin,
  match,
  safeUrl,
  sensitive,
  Prefs,
  Entry,
  Scene,
} from './shared'
let prefs: Prefs = { ...defaults },
  profile = '',
  port: chrome.runtime.Port | undefined,
  seq = 0,
  connected = false
let epoch = 0
let capabilities = { verify: false, missing: false, release: '' }
let connecting: Promise<void> | undefined
let retryAfter = 0
function ensureConnection() {
  if (connected) return Promise.resolve()
  if (!connecting)
    connecting = connect()
      .catch(() => {
        port?.disconnect()
        port = undefined
        connected = false
      })
      .finally(() => {
        connecting = undefined
      })
  return connecting
}
const demoUrl = chrome.runtime.getURL('try.html')
async function purge(site = '') {
  epoch++
  const result = call('clear', { site })
  void chrome.runtime.sendMessage({ op: 'invalidated' }).catch(() => {})
  for (const t of await chrome.tabs.query({}))
    if (t.id) void chrome.tabs.sendMessage(t.id, { op: 'purge' }).catch(() => {})
  return result
}
const pending = new Map<number, { parts: Uint8Array[]; finish: (x: any) => void }>()
const picked = new Set<number>(),
  tabs = new Map<number, string>()
function key(id: number) {
  if (!tabs.has(id)) tabs.set(id, crypto.randomUUID())
  return tabs.get(id)!
}
const busy = new Set<number>()
function call(op: string, data: object = {}): Promise<any> {
  const channel = port
  if (!channel) return Promise.resolve({ error: 'offline' })
  // Reserve room for timeline, settings and privacy requests during simultaneous tab updates.
  if ((op === 'put' && pending.size >= 20) || (pending.size >= 32 && op !== 'clear'))
    return Promise.resolve({ error: 'busy' })
  return new Promise((resolve) => {
    const rid = ++seq
    const timer = setTimeout(() => {
      pending.delete(rid)
      resolve({ error: 'timeout' })
    }, 6000)
    pending.set(rid, {
      parts: [],
      finish: (v) => {
        clearTimeout(timer)
        pending.delete(rid)
        resolve(v)
      },
    })
    try {
      channel.postMessage({ ...data, rid, op })
    } catch {
      pending.get(rid)?.finish({ error: 'offline' })
    }
  })
}
async function connect() {
  const p = chrome.runtime.connectNative('app.retroclick.local')
  port = p
  p.onDisconnect.addListener(() => {
    void chrome.runtime.lastError
    if (port !== p) return
    port = undefined
    connected = false
    capabilities = { verify: false, missing: false, release: '' }
    epoch++
    void chrome.runtime.sendMessage({ op: 'offline' }).catch(() => {})
    void chrome.tabs
      .query({})
      .then((ts) => {
        for (const t of ts)
          if (t.id) void chrome.tabs.sendMessage(t.id, { op: 'purge' }).catch(() => {})
      })
      .catch(() => {})
    for (const req of pending.values()) req.finish({ error: 'offline' })
    chrome.action.setBadgeText({ text: '!' }).catch(() => {})
  })
  p.onMessage.addListener((msg) => {
    if (port !== p) return
    const req = pending.get(msg.rid)
    if (!req) return
    try {
      if (msg.value && typeof msg.value === 'object' && !req.parts.length) {
        req.finish(msg.value)
        return
      }
      if (msg.seq !== req.parts.length || msg.seq > 12) throw Error()
      const chunk = atob(msg.data)
      const bytes = new Uint8Array(chunk.length)
      for (let i = 0; i < chunk.length; i++) bytes[i] = chunk.charCodeAt(i)
      req.parts.push(bytes)
      if (msg.last) {
        const arr = new Uint8Array(req.parts.reduce((n, p) => n + p.length, 0))
        let i = 0
        for (const part of req.parts) {
          arr.set(part, i)
          i += part.length
        }
        req.finish(JSON.parse(new TextDecoder().decode(arr)))
      }
    } catch {
      req.finish({ error: 'protocol' })
    }
  })
  const hello = await call('hello', { profile, v: 1, direct: true })
  if (hello?.version !== 1) {
    p.disconnect()
    if (port === p) port = undefined
    return
  }
  capabilities = {
    verify: hello.verify === true,
    missing: hello.missing === true,
    release: hello.release || '',
  }
  connected = !!(await call('settings', prefs)).ok
  if (!connected) {
    p.disconnect()
    if (port === p) port = undefined
    return
  }
  if (connected) {
    await chrome.action.setBadgeText({ text: '' })
    const { items = [] } = await call('list')
    for (const site of new Set<string>(items.map((x: Entry) => x.site)))
      if (!(await allowed(site))) await purge(site)
  }
}
async function allowed(site: string) {
  if (site === demoSite) return true
  return (
    !!site &&
    !prefs.exclude.includes(site) &&
    chrome.permissions.contains({ origins: [match(site)] })
  )
}
async function install() {
  const hosts = (await chrome.permissions.getAll()).origins?.filter((s) => /^https?:/.test(s)) || []
  const prior = await chrome.scripting.getRegisteredContentScripts()
  if (prior.length) await chrome.scripting.unregisterContentScripts({ ids: prior.map((s) => s.id) })
  if (!hosts.length) return
  await chrome.scripting.registerContentScripts([
    { id: 'rc', js: ['content.js'], matches: hosts, runAt: 'document_idle' },
  ])
  for (const tab of await chrome.tabs.query({})) {
    if (tab.id && !tab.incognito && (await allowed(origin(tab.url))))
      await chrome.scripting
        .executeScript({ target: { tabId: tab.id }, files: ['content.js'] })
        .catch(() => {})
  }
}
const init = (async () => {
  const cfg = (await chrome.storage.local.get(['profile', 'prefs'])) as {
    profile?: string
    prefs?: Prefs
  }
  profile = cfg.profile || crypto.randomUUID()
  prefs = { ...defaults, ...cfg.prefs }
  if (!cfg.profile) await chrome.storage.local.set({ profile })
  await chrome.storage.local.setAccessLevel?.({ accessLevel: 'TRUSTED_CONTEXTS' })
  await ensureConnection()
})()
let updates: Promise<void> = init
function syncScripts() {
  updates = updates.then(install, install).catch(() => {
    void chrome.action.setBadgeText({ text: '!' })
  })
}
chrome.runtime.onInstalled.addListener(syncScripts)
chrome.permissions.onAdded.addListener(syncScripts)
chrome.permissions.onRemoved.addListener(() => {
  void init.then(() => purge())
  syncScripts()
})
function resume(tabId: number) {
  void chrome.tabs.sendMessage(tabId, { op: 'resume' }).catch(() => {})
}
chrome.tabs.onActivated.addListener(({ tabId }) => resume(tabId))
chrome.tabs.onRemoved.addListener((id) => {
  const tab = tabs.get(id)
  if (tab) void call('close', { tab })
  picked.delete(id)
  tabs.delete(id)
})
const isPrivate = (s: string) => {
  try {
    return sensitive.test(decodeURIComponent(s))
  } catch {
    return true
  }
}
async function route(m: any, sender: chrome.runtime.MessageSender) {
  await init
  const revision = epoch
  const ui = sender.url === chrome.runtime.getURL('popup.html')
  const id = ui ? m.tabId : sender.tab?.id
  if (!ui && (!id || sender.frameId !== 0 || sender.tab?.incognito)) return { error: 'denied' }
  const demo = sender.url === demoUrl
  const site = demo ? demoSite : origin(sender.url)
  if (!demo && site === demoSite) return { error: 'denied' }
  // A page change may be the first sign of life after a connector failure.
  // Share one retry window across tabs when the native host is unavailable.
  const retry =
    !connected &&
    !ui &&
    m.op === 'gate' &&
    !prefs.paused &&
    (demo || (Date.now() >= retryAfter && (await allowed(site))))
  if (!connected && ((ui && m.op === 'status') || retry)) {
    retryAfter = Date.now() + 5000
    await ensureConnection()
    if (connected) {
      retryAfter = 0
      for (const t of await chrome.tabs.query({})) if (t.id && (ui || t.id !== id)) resume(t.id)
    }
  }
  if (ui) {
    if (m.op === 'status')
      return { prefs, connected, capabilities, picked: picked.has(id), tab: id ? key(id) : '' }
    if (m.op === 'pick' && Number.isInteger(id) && id > 0) {
      picked.has(id) ? picked.delete(id) : picked.add(id)
      resume(id)
      return { picked: picked.has(id) }
    }
    if (m.op === 'save') {
      const old = prefs
      prefs = { ...prefs, ...m.changes }
      epoch++
      await chrome.storage.local.set({ prefs })
      for (const s of prefs.exclude) if (!old.exclude.includes(s)) await purge(s)
      for (const s of old.exceptions) if (!prefs.exceptions.includes(s)) await purge(s)
      if (
        old.paused !== prefs.paused ||
        old.capture !== prefs.capture ||
        old.quality !== prefs.quality ||
        old.external !== prefs.external ||
        old.language !== prefs.language ||
        old.seconds !== prefs.seconds ||
        old.exclude.length > prefs.exclude.length ||
        old.exceptions.length < prefs.exceptions.length
      )
        for (const t of await chrome.tabs.query({}))
          if (t.id) void chrome.tabs.sendMessage(t.id, { op: 'resume' }).catch(() => {})
      return call('settings', prefs)
    }
    if (m.op === 'clear') return purge()
  }
  if (!connected) return { error: 'offline' }
  if (!ui && !(await allowed(site))) return { error: 'denied' }
  const on = !!sender.tab?.active
  const enabled =
    !prefs.paused &&
    (on || prefs.capture === 'all' || (prefs.capture === 'selected' && picked.has(id))) &&
    (demo || safeUrl(sender.url || '')) &&
    (!isPrivate(sender.url || '') || prefs.exceptions.includes(site))
  if (m.op === 'gate')
    return {
      enabled,
      quality: prefs.quality,
      external: !demo && prefs.external,
      language: prefs.language,
      epoch,
      renew: Math.min(15000, prefs.seconds * 750),
      sleep:
        prefs.paused ||
        (!on && prefs.capture !== 'all' && !(prefs.capture === 'selected' && picked.has(id))),
    }
  if (m.op === 'empty' && !ui && enabled && m.epoch === epoch) {
    if (busy.has(id)) return { error: 'busy' }
    const tab = tabs.get(id)
    return tab ? call('empty', { tab, at: m.at }) : { ok: true, history: false }
  }
  if (m.op === 'put' && !ui && enabled && m.epoch === epoch && !busy.has(id)) {
    busy.add(id)
    try {
      const scene = m.scene as Scene
      if (
        !scene?.blocks?.length ||
        scene.blocks.some((b) => b.url && !safeUrl(b.url)) ||
        new TextEncoder().encode(JSON.stringify(scene)).length > 900000
      )
        return { error: 'invalid' }
      return await call('put', { at: m.at, tab: key(id), site, scene, background: !on })
    } finally {
      busy.delete(id)
    }
  }
  const missing = ui && m.op === 'missing'
  if (m.op === 'list' || missing) {
    if (missing && !capabilities.missing) return { error: 'upgrade' }
    if (ui && m.single && !id) return { items: [] }
    const query = ui && typeof m.query === 'string' ? boundedText(m.query.trim(), 96) : ''
    const res = await call(missing ? 'missing' : 'list', {
      tab: (!ui || m.single) && id ? key(id) : '',
      query,
    })
    if (!missing && query && !res.searchable && res.items) return { error: 'upgrade' }
    if (!res.items) return res
    const sites = new Map<string, boolean>()
    const distinct = new Set<string>((res.items as Entry[]).map((item) => item.site))
    await Promise.all([...distinct].map(async (host) => sites.set(host, await allowed(host))))
    res.items = res.items.filter(
      (x: Entry & { url?: string }) =>
        sites.get(x.site) &&
        (ui || x.site === site) &&
        x.expires > Date.now() &&
        (!missing || (x.url && safeUrl(x.url))),
    )
    return revision === epoch ? res : { error: 'expired' }
  }
  if (m.op === 'seek' || m.op === 'open') {
    const verify = m.op === 'open' && capabilities.verify
    if (m.op === 'open' && (typeof m.url !== 'string' || !safeUrl(m.url)))
      return { error: 'invalid' }
    const res = verify
      ? await call('verify', { id: m.id, url: m.url })
      : await call('seek', { id: m.id })
    if (
      (verify ? !res.ok : !res.scene) ||
      res.expires <= Date.now() ||
      !(await allowed(res.site)) ||
      revision !== epoch ||
      res.expires <= Date.now() ||
      (!ui && (res.site !== site || res.tab !== key(id)))
    )
      return { error: 'expired' }
    if (m.op === 'seek') return res
    if (!verify && !(res.scene as Scene).blocks.some((b) => b.url === m.url))
      return { error: 'invalid' }
    let url = m.url
    if (res.site === demoSite) {
      const dest = new URL(url)
      if (dest.origin !== demoSite || !['/aurora', '/orbit', '/tide'].includes(dest.pathname))
        return { error: 'invalid' }
      url = chrome.runtime.getURL('found.html') + '?rewound#' + dest.pathname.slice(1)
    }
    await chrome.tabs.create({ url, active: true })
    return { ok: true }
  }
  return { error: 'unavailable' }
}
chrome.runtime.onMessage.addListener((m, s, respond) => {
  void route(m, s)
    .then(respond)
    .catch(() => respond({ error: 'unavailable' }))
  return true
})
