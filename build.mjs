import { build } from 'esbuild'
import { mkdir, writeFile, cp } from 'node:fs/promises'
const key =
  'MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAtAsq+j+egsZDZ0hXRRMrLI0D9/MZkrcE59SNkomaDoySbIeC94HG9ReqhiBTfsMo6JyuYvTeFHTrAYtpgrmTQSPG+b4fDuOBE+tF1WgNqjLVrDrYyxE4I7qXY0zmO734UeQDzevEzcDcaZXAHhiPtheaN3Y3A9YJhMVdzEQbppFhnKVQzRoaZINO25Y7LUM/MJiQUdKmqOiGpz9pX9ANGiscuN6O49LatiXFxUqqWcS7BcAdYCkHzubM1W9RdbLJvQQ0dc8r2W4POLGvLZXs3EZl8j3CeCQmNCMypCx8DhNbvQDzJEpue7DCn1e8p6TPCO1ObvzRSdC4f4XcbEu+mQIDAQAB'
for (const target of ['chromium', 'firefox']) {
  const outdir = 'dist/' + target
  await mkdir(outdir, { recursive: true })
  await cp('extension/ui', outdir, { recursive: true })
  const gecko = target === 'firefox'
  const manifest = {
    manifest_version: 3,
    name: 'RetroClick',
    version: '0.5.2',
    description:
      'Rewind a feed and open the link you missed. Temporary local history with the RetroClick desktop app.',
    permissions: ['scripting', 'nativeMessaging', 'storage', 'activeTab'],
    optional_host_permissions: ['https://*/*', 'http://*/*'],
    action: { default_popup: 'popup.html', default_title: 'RetroClick' },
    icons: { 128: 'icon.png' },
    incognito: 'not_allowed',
    ...(gecko
      ? {
          background: { scripts: ['background.js'] },
          browser_specific_settings: {
            gecko: {
              id: 'retroclick@retroclick.local',
              strict_min_version: '140.0',
              data_collection_permissions: { required: ['none'] },
            },
          },
        }
      : { key, background: { service_worker: 'background.js' } }),
  }
  await writeFile(outdir + '/manifest.json', JSON.stringify(manifest, null, 2))
  await build({
    entryPoints: [
      'extension/content.ts',
      'extension/background.ts',
      'extension/popup.ts',
      'extension/try.ts',
    ],
    bundle: true,
    outdir,
    target: ['chrome120', 'firefox140'],
    format: 'iife',
    ...(gecko ? { define: { chrome: 'globalThis.browser' } } : {}),
  })
}
