import { translatePage, translator } from './lang'

const $ = (id: string) => document.getElementById(id) as HTMLButtonElement

async function practice() {
  const { prefs } = await chrome.storage.local.get('prefs')
  const language = (prefs as { language?: string } | undefined)?.language
  translatePage(language)
  const t = translator(language)
  if (location.pathname === '/found.html') {
    const recovered = location.search === '?rewound'
    const art = location.hash.slice(1)
    const aurora = art === 'aurora'
    $('success').textContent = recovered
      ? t('✓ Link recovered', '✓ Link recuperado')
      : t('You opened a live link', 'Você abriu um link atual')
    document.querySelector<HTMLImageElement>('#art')!.src = aurora
      ? 'aurora.svg'
      : art === 'orbit'
        ? 'orbit.svg'
        : 'tide.svg'
    $('title').textContent = aurora
      ? t('A night under the northern lights', 'Uma noite sob a aurora')
      : art === 'orbit'
        ? t('The rings of Saturn', 'Os anéis de Saturno')
        : t('A light on the Atlantic', 'Uma luz no Atlântico')
    $('intro').textContent = recovered
      ? t(
          'The feed had already changed. RetroClick opened the destination from the earlier preview. Try the same gesture on a public site you choose.',
          'O feed já tinha mudado. O RetroClick abriu o destino da prévia anterior. Experimente o mesmo gesto em um site público de sua escolha.',
        )
      : t(
          'Try refreshing the practice feed before opening a story. Then hold Alt and scroll up to find it again.',
          'Experimente atualizar o feed de teste antes de abrir uma matéria. Depois, segure Alt e role para cima para encontrá-la.',
        )
    return
  }
  $('retry').onclick = $('restart').onclick = () => location.reload()
  let step = 0
  const hint = (message: string) => {
    if ($('hint').textContent !== message) $('hint').textContent = message
  }
  const failure = (paused: boolean) => {
    hint(
      paused
        ? t(
            'Resume capture in the extension, then retry.',
            'Retome a captura na extensão e tente de novo.',
          )
        : t('Check the native app installation.', 'Confira a instalação do aplicativo local.'),
    )
    $('retry').hidden = false
    $('refreshFeed').disabled = true
    $('rewind').hidden = true
  }
  let timeout = window.setTimeout(() => failure(false), 8500)
  window.addEventListener('retroclick-state', (e) => {
    const state = (e as CustomEvent<string>).detail
    clearTimeout(timeout)
    if (state !== 'captured') return failure(state === 'paused')
    $('retry').hidden = true
    if (step === 0) {
      $('refreshFeed').disabled = false
      hint(
        t(
          '1. Notice the aurora. Now refresh the feed.',
          '1. Veja a aurora. Agora atualize o feed.',
        ),
      )
    } else if (step >= 2) {
      $('rewind').hidden = false
      hint(
        t(
          '2. Hold Alt and scroll up. Click the aurora.',
          '2. Segure Alt e role para cima. Clique na aurora.',
        ),
      )
    }
  })
  $('refreshFeed').onclick = async () => {
    if (step) return
    $('refreshFeed').disabled = true
    step = 1
    hint(t('Saving this moment…', 'Guardando este instante…'))
    const pic = document.querySelector<HTMLImageElement>('#feature img')!
    const next = new Image()
    next.src = 'tide.svg'
    await next.decode()
    $('feature').setAttribute('href', 'found.html#tide')
    pic.src = next.src
    pic.alt = t('Lighthouse', 'Farol')
    $('headline').textContent = t('A light on the Atlantic', 'Uma luz no Atlântico')
    $('category').textContent = t('PORTUGAL   /   COASTLINES', 'PORTUGAL   /   LITORAL')
    step = 2
    timeout = window.setTimeout(() => failure(false), 8500)
  }
  await Promise.all([...document.images].map((i) => i.decode()))
  const script = document.createElement('script')
  script.src = chrome.runtime.getURL('content.js')
  document.body.append(script)
}
void practice()
