import {
  ask,
  defaults,
  demoSite,
  Entry,
  MissingLink,
  Scene,
  paint,
  Prefs,
  origin,
  match,
} from './shared'
import { translatePage, translator } from './lang'

const $ = (id: string) => document.getElementById(id) as HTMLInputElement
let current = 0,
  site = '',
  prefs: Prefs = { ...defaults },
  items: Entry[] = [],
  chosen = 0,
  stamp = 0,
  seq = 0,
  connected = false,
  offScreen = false
let asList = false,
  scene: Scene | undefined,
  timer = 0,
  opening = false
let t = translator()
const notice = (s = '') => {
  $('notice').textContent = s
}
function age(at: number) {
  const seconds = Math.max(0, Math.floor((Date.now() - at) / 1000))
  const ago =
    seconds < 60 ? seconds + ' s' : Math.floor(seconds / 60) + ' min ' + (seconds % 60) + ' s'
  return t(ago + ' ago', 'Há ' + ago)
}
function siteName(url: string) {
  return url === demoSite ? t('Practice feed', 'Feed de teste') : new URL(url).host
}
function controls() {
  const n = items.length,
    step = n - 1 - chosen
  $('older').disabled = step <= 0
  $('newer').disabled = chosen === 0
  $('range').disabled = n < 2
  $('range').max = String(Math.max(0, n - 1))
  $('range').value = String(Math.max(0, step))
  $('count').textContent = n ? step + 1 + ' / ' + n : ''
  $('sceneInfo').hidden = offScreen || !n
  $('offInfo').hidden = !offScreen
  $('timelineView').setAttribute('aria-pressed', String(!offScreen))
  $('missing').setAttribute('aria-pressed', String(offScreen))
}
function empty(message: string, demo = false) {
  stamp = 0
  scene = undefined
  $('contextBar').hidden = true
  $('offInfo').hidden = !offScreen
  $('contextTitle').textContent = $('contextDestination').textContent = ''
  $('contextDestination').title = ''
  $('openResult').disabled = true
  $('openResult').onclick = $('returnResults').onclick = null
  const wrap = document.createElement('div')
  wrap.className = 'empty'
  const p = document.createElement('p')
  p.textContent = message
  wrap.append(p)
  if (demo) {
    const button = document.createElement('button')
    button.textContent = t('Try on a sample feed', 'Testar com um feed de exemplo')
    button.className = 'primary'
    button.onclick = practice
    wrap.append(button)
  }
  $('preview').replaceChildren(wrap)
  $('links').hidden = true
  $('when').textContent = $('source').textContent = $('source').title = ''
  $('offCount').textContent = ''
}
function reset() {
  ++seq
  clearTimeout(timer)
  cancelAnimationFrame(scheduled)
  items = []
  chosen = 0
  controls()
  empty('')
}
async function openDestination(id: number, url: string) {
  if (opening) return
  opening = true
  try {
    const r = await ask('open', { id, url })
    if (!r.ok)
      notice(t('That link expired or is unavailable.', 'O destino expirou ou não está disponível.'))
  } finally {
    opening = false
  }
}
function row(id: number, url: string, label: string, details: string, image?: string) {
  const button = document.createElement('button')
  button.className = 'result'
  button.title = url
  if (image?.startsWith('data:image/jpeg;base64,')) {
    const thumb = document.createElement('img')
    thumb.src = image
    thumb.alt = ''
    button.append(thumb)
  }
  const text = document.createElement('div'),
    heading = document.createElement('b'),
    dest = document.createElement('span')
  heading.textContent = label || new URL(url).host
  heading.dir = 'auto'
  dest.textContent = details
  dest.dir = 'ltr'
  text.append(heading, dest)
  const arrow = document.createElement('span')
  arrow.textContent = '↗'
  arrow.setAttribute('aria-hidden', 'true')
  button.append(text, arrow)
  button.onclick = (event) => {
    if (event.isTrusted) void openDestination(id, url)
  }
  return button
}
function render() {
  const e = items[chosen]
  if (!scene || !e || Date.now() >= stamp) return
  const links = new Map<string, { label: string; img?: string; rank: number }>()
  for (const b of scene.blocks) {
    if (!b.url) continue
    const prior = links.get(b.url)
    const rank = (b.fit ? 0 : 10000) + b.size * 100 + Math.min(99, b.label.length)
    links.set(b.url, {
      label: !prior || rank > prior.rank ? b.label : prior.label,
      img: b.img || prior?.img,
      rank: Math.max(prior?.rank || 0, rank),
    })
  }
  const btn = $('links')
  btn.hidden = !links.size
  btn.textContent = asList
    ? t('Preview', 'Ver prévia')
    : links.size === 1
      ? '1 link'
      : links.size + ' links'
  btn.setAttribute('aria-pressed', String(asList))
  if (!asList || !links.size) {
    paint($('preview'), scene, (url) => void openDestination(e.id, url))
    return
  }
  const result = document.createElement('div')
  result.className = 'results'
  for (const [url, b] of links)
    result.append(row(e.id, url, b.label, e.site === demoSite ? siteName(e.site) : url, b.img))
  $('preview').replaceChildren(result)
}
type ResultPosition = { id: number; url: string; scroll: number }
async function inspectLink(link: MissingLink, scroll: number) {
  const request = ++seq
  notice()
  empty(t('Loading…', 'Carregando…'))
  stamp = link.expires
  $('offInfo').hidden = true
  $('contextBar').hidden = false
  $('contextTitle').textContent = link.label || siteName(link.url)
  const dest = link.site === demoSite ? siteName(link.site) : link.url
  $('contextDestination').textContent = $('contextDestination').title = dest
  $('returnResults').onclick = () => {
    // Reload so expired or revoked results cannot reappear on Back.
    reset()
    $('query').focus()
    void list({ id: link.id, url: link.url, scroll })
  }
  $('returnResults').focus()
  const res = await ask('seek', { id: link.id })
  if (request !== seq) return
  if (
    !res.scene ||
    res.expires <= Date.now() ||
    !res.scene.blocks.some((b: { url?: string }) => b.url === link.url)
  ) {
    notice(t('That preview is no longer available.', 'Essa prévia não está mais disponível.'))
    $('returnResults').click()
    return
  }
  stamp = res.expires
  paint($('preview'), res.scene, { highlight: link.url })
  $('openResult').disabled = false
  $('openResult').onclick = (event) => {
    if (event.isTrusted) void openDestination(link.id, link.url)
  }
}
function missingRows(rows: MissingLink[], more: boolean, restore?: ResultPosition) {
  let selected: HTMLButtonElement | undefined
  empty('')
  const result = document.createElement('div')
  result.className = 'results'
  stamp = Math.min(...rows.map((e) => e.expires))
  for (const e of rows) {
    const details = [e.site === demoSite ? siteName(e.site) : new URL(e.url).host, age(e.at)]
    if (e.closed) details.push(t('Closed tab', 'Aba fechada'))
    const group = document.createElement('div')
    group.className = 'missingRow'
    const inspect = document.createElement('button')
    inspect.className = 'inspect'
    if (restore?.id === e.id && restore.url === e.url) selected = inspect
    inspect.textContent = t('Preview', 'Ver prévia')
    inspect.setAttribute('aria-label', inspect.textContent + ' · ' + (e.label || siteName(e.url)))
    inspect.onclick = () => void inspectLink(e, result.scrollTop)
    group.append(row(e.id, e.url, e.label, details.join(' · ')), inspect)
    result.append(group)
  }
  $('preview').replaceChildren(result)
  if (restore) {
    result.scrollTop = restore.scroll
    selected?.focus()
  }
  $('offCount').textContent =
    rows.length + (more ? '+' : '') + (rows.length === 1 ? ' link' : ' links')
}
$('links').onclick = () => {
  asList = !asList
  render()
}
async function view() {
  const id = ++seq,
    e = items[chosen]
  controls()
  if (!e || offScreen) return
  empty(t('Loading…', 'Carregando…'))
  const res = await ask('seek', { id: e.id })
  if (id !== seq) return
  if (!res.scene || res.expires <= Date.now()) {
    empty(
      t(
        'This moment expired. Refresh the timeline.',
        'Registro expirado ou removido. Atualize o histórico.',
      ),
    )
    return
  }
  stamp = res.expires
  scene = res.scene
  $('source').title = e.site === demoSite ? siteName(e.site) : e.site
  $('source').textContent =
    siteName(e.site) +
    (e.closed
      ? t(' · Closed tab', ' · Aba fechada')
      : e.background
        ? t(' · Background', ' · Em segundo plano')
        : '')
  $('when').textContent = age(e.at)
  render()
}
function placeholder(query: string, error?: string) {
  if (error === 'upgrade')
    return t(
      'Update the native app to use this feature.',
      'Atualize o aplicativo nativo para usar este recurso.',
    )
  if (!connected || error === 'offline')
    return t(
      'Connect the native app first.\nInstall RetroClick from the same release, then press Refresh.',
      'Aplicativo local desconectado.\nInstale o RetroClick da mesma versão e clique em Atualizar histórico.',
    )
  if (error)
    return t('History unavailable. Try refreshing.', 'Histórico indisponível. Tente atualizar.')
  if (query)
    return t(
      'Nothing found.\nTry a different word or select all tabs.',
      'Nenhum registro encontrado.\nTente outra palavra ou selecione todas as abas.',
    )
  if (prefs.paused)
    return t(
      'Capture is paused. Press Resume to save new moments.',
      'Captura pausada. Clique em Retomar para guardar novas prévias.',
    )
  if (offScreen) return t('No links have disappeared yet.', 'Nenhum link desapareceu ainda.')
  if (!site)
    return t(
      'Try the demo without giving access to any websites.',
      'Teste a demonstração sem dar acesso a nenhum site.',
    )
  if (prefs.exclude.includes(site))
    return t('You blocked this site in Settings.', 'Site bloqueado nas preferências.')
  if (!$('site').disabled)
    return t(
      'Choose a public site to start. RetroClick keeps recent links on this device.',
      'Escolha um site público para começar. O RetroClick mantém os links recentes neste dispositivo.',
    )
  return t(
    'Waiting for visible content.\nSome pages are excluded for privacy.',
    'Aguardando conteúdo visível.\nAlgumas páginas são excluídas por privacidade.',
  )
}
async function list(restore?: ResultPosition) {
  clearTimeout(timer)
  if (!$('options').hidden) return
  const id = ++seq,
    query = $('query').value.trim()
  const res = await ask(offScreen ? 'missing' : 'list', {
    single: $('scope').value === 'one',
    tabId: current,
    query,
  })
  if (id !== seq) return
  items = offScreen ? [] : res.items || []
  chosen = 0
  controls()
  $('usage').textContent = res.cap
    ? (res.used < 104858
        ? Math.ceil(res.used / 1024) + ' KiB'
        : (res.used / 1048576).toFixed(1) + ' MiB') +
      ' / ' +
      res.cap / 1048576 +
      ' MiB'
    : ''
  if (offScreen && res.items?.length) missingRows(res.items, res.more, restore)
  else if (items.length) await view()
  else
    empty(
      placeholder(query, res.error),
      connected && !query && !prefs.paused && !offScreen && !res.error,
    )
}
function mode(off: boolean) {
  offScreen = off
  reset()
  void list()
}
$('missing').onclick = () => mode(true)
$('timelineView').onclick = () => mode(false)
$('query').oninput = () => {
  reset()
  empty(t('Searching…', 'Buscando…'))
  timer = window.setTimeout(list, 140)
}
function practice() {
  void chrome.tabs.create({ url: chrome.runtime.getURL('try.html') })
}
$('try').onclick = practice
$('refresh').onclick = async () => {
  notice()
  await status()
  await list()
}
function settingsTitle() {
  const shown = !$('options').hidden
  $('settings').setAttribute('aria-expanded', String(shown))
  $('settings').title = shown ? t('Back', 'Voltar') : t('Settings', 'Configurações')
  $('settings').setAttribute('aria-label', $('settings').title)
  $('back').hidden = !shown
}
async function status() {
  const r = await ask('status', { tabId: current })
  if (!r.prefs) {
    empty(t('Extension unavailable.', 'Extensão indisponível.'))
    return
  }
  prefs = r.prefs
  connected = r.connected
  t = translator(prefs.language)
  translatePage(prefs.language)
  settingsTitle()
  $('health').textContent = connected
    ? prefs.paused
      ? t('Paused', 'Pausado')
      : t('Local', 'Local')
    : t('Offline', 'Sem conexão')
  $('health').dataset.on = String(connected && !prefs.paused)
  $('pause').disabled = false
  $('target').textContent = site
    ? siteName(site)
    : t('Open a website for site controls', 'Abra um site para ajustar o acesso')
  $('domain').textContent = site ? siteName(site) : ''
  $('scope').querySelector('option[value=one]')?.toggleAttribute('disabled', !site)
  $('pause').textContent = prefs.paused ? t('Resume', 'Retomar') : t('Pause', 'Pausar')
  $('pick').textContent = r.picked
    ? t('Deselect tab', 'Remover seleção')
    : t('Pick this tab', 'Escolher esta aba')
  $('exclude').textContent = prefs.exclude.includes(site)
    ? t('Unblock', 'Remover bloqueio')
    : t('Block site', 'Nunca neste site')
  $('exception').textContent = prefs.exceptions.includes(site)
    ? t('Remove exception', 'Retirar exceção')
    : t('Allow restricted paths', 'Permitir página restrita')
  for (const k of ['language', 'seconds', 'mb', 'quality', 'capture', 'mode'] as const)
    $(k).value = String(prefs[k])
  $('external').checked = prefs.external
  const web = !!site && site !== demoSite
  $('site').disabled = !web || (await chrome.permissions.contains({ origins: [match(site)] }))
  $('access').hidden = !web || $('site').disabled || prefs.exclude.includes(site) || !connected
  $('global').disabled = await chrome.permissions.contains({
    origins: ['https://*/*', 'http://*/*'],
  })
  if ($('global').disabled)
    $('global').textContent = t('All sites allowed', 'Todos os sites autorizados')
  $('revoke').disabled = !(await chrome.permissions.getAll()).origins?.length
  for (const k of ['pick', 'exclude', 'exception']) $(k).disabled = !web
  $('versions').textContent =
    'RetroClick ' +
    chrome.runtime.getManifest().version +
    ' · ' +
    t('Native app', 'Aplicativo') +
    ' ' +
    (r.capabilities?.release || '—')
}
async function save(changes: Partial<Prefs>) {
  const r = await ask('save', { changes })
  await status()
  if (!r.ok)
    notice(
      t(
        'Check the native connection and refresh.',
        'Confira a conexão com o aplicativo e atualize.',
      ),
    )
  await list()
}
function showSettings(show: boolean) {
  $('options').hidden = !show
  $('play').hidden = show
  settingsTitle()
  notice()
  if (show) reset()
  else void list()
}
$('settings').onclick = () => showSettings($('options').hidden)
$('save').onclick = async () => {
  if (!$('seconds').reportValidity() || !$('mb').reportValidity()) return
  await save({
    language: $('language').value,
    seconds: Number($('seconds').value),
    mb: Number($('mb').value),
    quality: $('quality').value,
    external: $('external').checked,
    capture: $('capture').value,
    mode: $('mode').value,
  })
  showSettings(false)
}
$('pause').onclick = () => save({ paused: !prefs.paused })
$('clear').onclick = async () => {
  reset()
  const result = await ask('clear')
  await list()
  notice(
    result.ok
      ? t('History cleared for this profile.', 'Histórico deste perfil apagado.')
      : t('Offline. Deletion could not be confirmed.', 'Sem conexão. Exclusão não confirmada.'),
  )
}
$('scope').onchange = () => void list()
let scheduled = 0
$('range').oninput = () => {
  ++seq
  chosen = items.length - 1 - Number($('range').value)
  cancelAnimationFrame(scheduled)
  scheduled = requestAnimationFrame(() => void view())
}
$('older').onclick = () => {
  chosen = Math.min(items.length - 1, chosen + 1)
  void view()
}
$('newer').onclick = () => {
  chosen = Math.max(0, chosen - 1)
  void view()
}
$('pick').onclick = async () => {
  await ask('pick', { tabId: current })
  await status()
  notice(
    t(
      'Selected tabs are used in Active and selected mode.',
      'A seleção vale no modo Ativa e escolhidas.',
    ),
  )
}
for (const name of ['exclude', 'exceptions'] as const) {
  $(name === 'exclude' ? name : 'exception').onclick = () =>
    save({
      [name]: prefs[name].includes(site)
        ? prefs[name].filter((s) => s !== site)
        : [...prefs[name], site],
    })
}
async function grant(origins: string[]) {
  try {
    if (await chrome.permissions.request({ origins })) {
      await status()
      notice(
        t(
          'Access granted. Capture follows your settings.',
          'Acesso concedido. A captura depende da página e das preferências.',
        ),
      )
      window.setTimeout(list, 900)
    } else notice(t('Access declined.', 'Acesso não concedido.'))
  } catch {
    notice(t('The browser did not grant access.', 'O navegador não concedeu a autorização.'))
  }
}
$('site').onclick = () => grant([match(site)])
$('global').onclick = () => grant(['http://*/*', 'https://*/*'])
$('revoke').onclick = async () => {
  const p = await chrome.permissions.getAll()
  if (p.origins?.length) await chrome.permissions.remove({ origins: p.origins })
  await status()
  await list()
}
chrome.runtime.onMessage.addListener((m) => {
  if (m.op === 'offline') {
    connected = false
    reset()
    $('health').textContent = t('Offline', 'Sem conexão')
    $('health').dataset.on = 'false'
    empty(placeholder('', 'offline'))
  }
  if (m.op === 'invalidated') {
    reset()
    void status().then(() => list())
  }
})
window.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    if (!$('contextBar').hidden) $('returnResults').click()
    else if (!$('options').hidden) showSettings(false)
    else if ($('query').value) {
      $('query').value = ''
      void list()
    } else window.close()
    e.preventDefault()
    return
  }
  if (e.target === $('query') && e.key === 'ArrowDown') {
    const first = $('preview').querySelector<HTMLButtonElement>('.result')
    if (first) {
      e.preventDefault()
      first.focus()
    }
    return
  }
  if (
    $('play').hidden ||
    e.target instanceof HTMLInputElement ||
    e.target instanceof HTMLSelectElement
  )
    return
  if (e.key === '/') {
    e.preventDefault()
    $('query').focus()
  }
  if (offScreen) return
  if (e.key === 'ArrowLeft') $('older').click()
  if (e.key === 'ArrowRight') $('newer').click()
})
setInterval(() => {
  if (stamp && Date.now() >= stamp) {
    empty(t('Expired.', 'O registro expirou.'))
    if (!$('play').hidden) void list()
  }
  if (stamp && items[chosen]) $('when').textContent = age(items[chosen].at)
}, 300)
void (async () => {
  const [tab] = await chrome.tabs.query({ currentWindow: true, active: true })
  current = tab?.id || 0
  site = tab?.url === chrome.runtime.getURL('try.html') ? demoSite : origin(tab?.url)
  await status()
  await list()
})()
