// Language is a local preference. Browser locale is the default.
export function portuguese(language?: string) {
  return (language && language !== 'auto' ? language : chrome.i18n.getUILanguage())
    .toLowerCase()
    .startsWith('pt')
}

export function translator(language?: string) {
  const pt = portuguese(language)
  return (en: string, br: string) => (pt ? br : en)
}

// The markup is usable in English before settings arrive. Translate text only,
// never pass site data through innerHTML or a string template.
export function translatePage(language?: string) {
  const pt = portuguese(language)
  document.documentElement.lang = pt ? 'pt-BR' : 'en'
  for (const el of document.querySelectorAll<HTMLElement>('[data-pt]')) {
    const attr = el.dataset.attr
    el.dataset.en ??= (attr ? el.getAttribute(attr) : el.textContent) || ''
    const text = (pt ? el.dataset.pt : el.dataset.en) || ''
    if (attr) {
      el.setAttribute(attr, text)
      if (attr === 'title' || attr === 'placeholder') el.setAttribute('aria-label', text)
    } else el.textContent = text
  }
}
