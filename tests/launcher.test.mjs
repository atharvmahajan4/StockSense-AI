import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'

const html = readFileSync(new URL('../launch/index.html', import.meta.url), 'utf8')
const script = html.split('<script>')[1].split('</script>')[0]
const site = 'https://stocksense-retail.onrender.com/'

async function launch(referrer = '', failures = 0) {
  let now = 100000
  const ui = { a: { href: site }, p: {}, progress: {}, button: {} }
  const redirects = []
  await runInNewContext(script, {
    document: { referrer, querySelector: key => ui[key] },
    sessionStorage: { getItem: () => '99000', setItem() {} },
    location: { replace: url => redirects.push(url) },
    Date: { now: () => now },
    AbortController,
    setTimeout(fn, ms) {
      if (ms === 12000) return
      now += ms
      fn()
    },
    clearTimeout() {},
    fetch: async () => ({ ok: true, json: async () => ({ ready: failures-- <= 0 }) })
  }, { timeout: 1000 })
  return { redirects, ui }
}

test('quick reopen from outside the shop redirects immediately', async () => {
  assert.deepEqual((await launch()).redirects, [site])
})

test('returning from the shop avoids a redirect loop', async () => {
  const { redirects, ui } = await launch(site)
  assert.deepEqual(redirects, [])
  assert.match(ui.p.textContent, /Open directly/)
  assert.ok(html.includes('href="' + site + '"'))
})

test('temporary readiness failures recover automatically', async () => {
  assert.deepEqual((await launch('', 2)).redirects, [site])
})

test('timeout offers a retry without redirecting', async () => {
  const { redirects, ui } = await launch('', Infinity)
  assert.deepEqual(redirects, [])
  assert.equal(ui.button.hidden, false)
  assert.equal(ui.progress.hidden, true)
})
