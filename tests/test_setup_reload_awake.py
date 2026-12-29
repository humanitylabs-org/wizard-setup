#!/usr/bin/env python3
"""A setup page that loads after the wake-up check answered goes straight into the first chat (wizard-os#1745).

On a Mac, "Getting <name> ready…" finished, then the screen flashed back to that waiting card for a moment before
"<name> is awake". The Mac window reloads its setup page (WizardOS's setup copy changed, a load retry, setup opened
again), and a page that opened at step 3 always ran a second wake-up check: the waiting card came back for as long as
that check took. Every load also drew the Name card first, until the Wizard's answers arrived. Since Robert's
29 Dec 2026 design there is no "is awake" card at all: the answered check opens the first chat (/api/finish).

The page's whole script runs in node on the real markup (the small DOM from test_setup_keep_brain.py), with the setup
server's answers stubbed, and the test reads which card shows.
"""
import importlib.util
import json
import shutil
import subprocess
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('keep_brain', HERE / 'test_setup_keep_brain.py')
kb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kb)
PAGE, between, Tree, DOM = kb.PAGE, kb.between, kb.Tree, kb.DOM


def main_markup():
    tree = Tree()
    tree.feed(between('<main class="card">', '</main>') + '</main>')
    return tree.root


SCRIPT = between('<script>\nconst $ = ', '</script>')[len('<script>\n'):]

HARNESS = r"""
const body = new El(__MARKUP__, null)
for (const e of body.all()) e.style = {}
// What the rest of the page's start-up calls on elements (the keep-brain DOM covers only step 2's code).
const move = (el) => { if (el.parent) el.parent.children.splice(el.parent.children.indexOf(el), 1) }
Object.assign(El.prototype, {
  prepend(el) { move(el); this.children.unshift(el); el.parent = this },
  append(el) { move(el); this.children.push(el); el.parent = this }, appendChild(el) { this.append(el); return el },
  remove() { move(this) }, setAttribute(k, v) { this.attrs[k] = String(v) }, getAttribute(k) { return this.attrs[k] ?? null },
  removeAttribute(k) { delete this.attrs[k] }, blur() {}, select() {},
})
const calls = []
const store = () => { const m = new Map(); return { getItem: (k) => m.has(k) ? m.get(k) : null, setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) } }
globalThis.sessionStorage = store(); globalThis.localStorage = store()
globalThis.location = { pathname: '/', search: '', replace: (u) => calls.push('replace ' + u) }
globalThis.document = { hidden: false, activeElement: null, body, addEventListener() {},
  querySelector: (s) => body.querySelector(s), querySelectorAll: (s) => body.querySelectorAll(s),
  createElement: (t) => { const e = new El({ tag: t, attrs: {}, children: [] }, null); e.style = {}; return e } }
globalThis.window = globalThis; globalThis.addEventListener = () => {}
globalThis.setInterval = () => 0; globalThis.clearInterval = () => {}
globalThis.WizPhoneConnect = { create: () => ({ enter() {}, leave() {}, back: () => false }) }
const answers = { '/api/state': __STATE__, '/api/voice/status': { state: 'ready' }, '/api/finish': __FINISH__ }
globalThis.fetch = async (url, opts = {}) => {
  calls.push(`${opts.method || 'GET'} ${url}`)
  const path = String(url).split('?')[0]
  if (path === '/api/finish' && answers['/api/finish'] === null)
    return { ok: false, status: 500, json: async () => ({ error: 'The first chat did not open. Try again.' }) }
  const body = path === '/api/verify' ? { reply: 'A new check ran.' } : path === '/api/step' ? answers['/api/state'] : (answers[path] || {})
  return { ok: true, status: 200, json: async () => body }
}
const shown = () => body.querySelectorAll('section').filter((s) => !s.classList.contains('hidden')).map((s) => s.dataset.step)
const atLoad = shown()
__SCRIPT__
setTimeout(() => console.log(JSON.stringify({ atLoad, shown: shown(), h3: $('#h3').textContent, l3: $('#l3').textContent,
  reply: $('#reply').textContent, replyHidden: $('#reply').classList.contains('hidden'), next3: $('#next3').disabled,
  verifies: calls.filter((c) => c.endsWith('/api/verify')).length, focus: document.activeElement === $('#name'), calls,
  err3: $('#err3').textContent, next3Text: $('#next3').textContent, next3Hidden: $('#next3').classList.contains('hidden'),
  back3Hidden: $('#back3').classList.contains('hidden') })), 50)
"""


@unittest.skipUnless(shutil.which('node'), 'node not installed')
class ReloadAfterTheCheck(unittest.TestCase):
    TARGET = {'target': '/wizard-os-home/?session=wizard_1'}

    def load(self, state, finish=TARGET):
        # The page's own focus() call: remember which element took it.
        dom = DOM.replace('focus() {}', 'focus() { document.activeElement = this }')
        script = dom + HARNESS.replace('__MARKUP__', json.dumps(main_markup())).replace(
            '__STATE__', json.dumps(state)).replace('__FINISH__', json.dumps(finish)).replace('__SCRIPT__', SCRIPT)
        res = subprocess.run(['node', '-e', script], capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout.strip().splitlines()[-1])

    WOKE = {'name': 'testy', 'brain': {'kind': 'claude', 'label': 'Claude account'}, 'verified': True,
            'verifyReply': "Hi, I'm testy.", 'step': '3', 'stepBy': 'another page', 'stepAt': 5}

    def test_a_load_after_the_check_answered_opens_the_first_chat_with_no_second_check(self):
        out = self.load(self.WOKE)
        self.assertEqual(out['shown'], ['3'])
        self.assertEqual(out['h3'], 'Getting testy ready…', 'no "<name> is awake" card (Robert, 29 Dec)')
        self.assertTrue(out['replyHidden'], 'the first words bubble is gone: the chat welcomes the owner')
        self.assertEqual(out['verifies'], 0, 'a second wake-up check ran: the waiting card flashed back')
        self.assertIn('POST /api/finish', out['calls'])
        self.assertIn('replace /wizard-os-home/?session=wizard_1', out['calls'])

    def test_a_load_before_the_check_answered_still_runs_it_then_opens_the_chat(self):
        out = self.load({**self.WOKE, 'verified': False, 'verifyReply': None})
        self.assertEqual(out['verifies'], 1)
        self.assertNotIn('is awake', out['h3'])
        self.assertTrue(out['replyHidden'])
        calls = out['calls']
        self.assertLess(calls.index('POST /api/verify'), calls.index('POST /api/finish'), 'the chat opens only once it answered')
        self.assertIn('replace /wizard-os-home/?session=wizard_1', calls)

    def test_no_card_shows_before_the_page_knows_the_step(self):
        out = self.load(self.WOKE)
        self.assertEqual(out['atLoad'], [], 'a card showed before the Wizard answered (the Name card flashed)')

    def test_a_fresh_setup_still_opens_on_name_with_the_field_focused(self):
        out = self.load({})
        self.assertEqual(out['shown'], ['1'])
        self.assertTrue(out['focus'])
        self.assertEqual(out['verifies'], 0)


if __name__ == '__main__':
    unittest.main()
