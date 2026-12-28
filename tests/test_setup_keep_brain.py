#!/usr/bin/env python3
"""Change brain keeps the brain already connected, and a slow Hermes start is said (wizard-setup#14).

After "<name> is awake", Change brain showed the brain step as if nothing was connected, and tapping Claude started
a new claude.ai sign-in at once: the owner had to sign in again to keep the brain he had. Then one "Connecting" label
covered minutes of server work (the sign-in, a Hermes restart and its health wait), and a Hermes that wasn't back in
time was answered as plain success.

The page code runs in node on the real step-2 markup (a small DOM good for the selectors this code uses); the server
parts run against server.py with Docker and Hermes stubbed.
"""
import asyncio
import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PAGE = (HERE.parent / 'static/index.html').read_text()
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr'}


def between(start, end, text=PAGE):
    i = text.index(start)
    return text[i:text.index(end, i + len(start))]


class Tree(HTMLParser):
    """The step-2 markup as nested dicts, for the node DOM below."""

    def __init__(self):
        super().__init__()
        self.root = {'tag': 'body', 'attrs': {}, 'children': []}
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = {'tag': tag, 'attrs': {k: v or '' for k, v in attrs}, 'children': []}
        self.stack[-1]['children'].append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        while len(self.stack) > 1:
            if self.stack.pop()['tag'] == tag:
                break

    def handle_data(self, data):
        if data.strip():
            self.stack[-1]['children'].append({'text': data})


def step2_markup():
    tree = Tree()
    tree.feed(between('<section data-step="2"', '</section>') + '</section>')
    return tree.root


DOM = r"""
class El {
  constructor(n, parent) {
    this.tagName = n.tag; this.parent = parent; this.attrs = { ...n.attrs }; this.children = []; this.text = ''
    this.dataset = {}; for (const [k, v] of Object.entries(n.attrs)) if (k.startsWith('data-')) this.dataset[k.slice(5).replace(/-(.)/g, (_, c) => c.toUpperCase())] = v
    const cls = new Set((n.attrs.class || '').split(/\s+/).filter(Boolean))
    this.classList = { add: (c) => cls.add(c), remove: (c) => cls.delete(c), contains: (c) => cls.has(c),
      toggle: (c, on) => { on = on === undefined ? !cls.has(c) : !!on; on ? cls.add(c) : cls.delete(c); return on } }
    this.listeners = {}; this.disabled = 'disabled' in n.attrs; this.value = ''
    for (const c of n.children) { if (c.text !== undefined) this.text += c.text; else this.children.push(new El(c, this)) }
  }
  get id() { return this.attrs.id || '' }
  get textContent() { return this.text + this.children.map((c) => c.textContent).join('') }
  set textContent(v) { this.text = String(v); this.children = [] }
  set innerHTML(v) { this.textContent = String(v).replace(/<[^>]*>/g, '') }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn) }
  click() { for (const fn of this.listeners.click || []) fn({ target: this }) }
  focus() {} scrollIntoView() {}
  contains(el) { for (let e = el; e; e = e.parent) if (e === this) return true; return false }
  after(el) { el.parent.children.splice(el.parent.children.indexOf(el), 1); const i = this.parent.children.indexOf(this); this.parent.children.splice(i + 1, 0, el); el.parent = this.parent }
  closest(sel) { for (let e = this; e; e = e.parent) if (matches(e, sel)) return e; return null }
  all() { return this.children.flatMap((c) => [c, ...c.all()]) }
  querySelectorAll(sel) { return this.all().filter((e) => matches(e, sel)) }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null }
}
// Selectors: lists, descendant and child combinators, tag, #id, .class, [attr="v"], [attr], :not(simple).
function simple(e, s) {
  let rest = s
  const nots = []; rest = rest.replace(/:not\(([^)]*)\)/g, (_, x) => { nots.push(x); return '' })
  const tag = rest.match(/^[a-z][a-z0-9]*/i); if (tag && e.tagName !== tag[0].toLowerCase()) return false
  for (const [, id] of rest.matchAll(/#([\w-]+)/g)) if (e.id !== id) return false
  for (const [, c] of rest.matchAll(/\.([\w-]+)/g)) if (!e.classList.contains(c)) return false
  for (const [, k, v] of rest.matchAll(/\[([\w-]+)(?:="([^"]*)")?\]/g)) if (!(k in e.attrs) || (v !== undefined && e.attrs[k] !== v)) return false
  return nots.every((x) => !simple(e, x))
}
function matches(e, sel) {
  return sel.split(',').some((one) => {
    const parts = one.trim().split(/\s*(>)\s*|\s+/).filter((p) => p !== undefined && p !== '')
    let i = parts.length - 1
    if (!simple(e, parts[i])) return false
    let cur = e
    while (--i >= 0) {
      const child = parts[i] === '>'; if (child) i--
      if (child) { cur = cur.parent; if (!cur || !simple(cur, parts[i])) return false }
      else { cur = cur.parent; while (cur && !simple(cur, parts[i])) cur = cur.parent; if (!cur) return false }
    }
    return true
  })
}
"""


@unittest.skipUnless(shutil.which('node'), 'node not installed')
class KeepBrainPage(unittest.TestCase):
    def run_page(self, scenario):
        code = (between('// Back on the brain step with a brain already connected', "// The Mac app's sign-in window")
                + between("$$('.choice:not([data-app])').forEach((btn) => btn.addEventListener('click', () => {",
                          '\n}))\n') + '\n}))\n')
        script = DOM + f"""
const body = new El({json.dumps(step2_markup())}, null)
const $ = (s) => body.querySelector(s), $$ = (s) => body.querySelectorAll(s)
const calls = []
let state = {{}}, preboot = false, brainKind = null, codexGeneration = 0
const shareDraft = () => {{}}, signIn = () => {{}}, requestAnimationFrame = (f) => f()
const stopCodex = () => calls.push('stop'), startCodex = () => calls.push('startCodex')
const chatgptDeferred = () => false, chatgptLater = () => calls.push('later')
async function startClaude() {{}}
const queueCodex = (fn) => {{ calls.push(fn === startClaude ? 'startClaude' : 'other') }}
const starts = () => calls.filter((c) => c === 'startClaude' || c === 'startCodex').length
const look = () => ({{ next2: $('#next2').textContent, disabled: $('#next2').disabled, starts: starts(),
  connected: $$('.brainopt.connected').map((o) => o.dataset.kind), sel: $$('.brainopt.sel').map((o) => o.dataset.kind),
  label: $('.choice[data-kind="claude"] > div > span').textContent, other: $('#conn2').classList.contains('show'),
  otherIn: $('#conn2').parent.dataset.kind, otherText: $('#conn2Other').textContent, keeping: keeping() }})
{code}
const out = {{}}
{scenario}
console.log(JSON.stringify(out))
"""
        res = subprocess.run(['node', '-e', script], capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    CLAUDE = "state = { name: 'Merlin', verified: true, brain: { kind: 'claude', label: 'Claude account' } }\n"

    def test_back_on_the_brain_step_claude_is_connected_and_tapping_it_signs_in_nowhere(self):
        out = self.run_page(self.CLAUDE + """
brainStep(false); out.back = look()
$('.choice[data-kind="claude"]').click(); out.tapped = look()
""")
        for when in ('back', 'tapped'):
            got = out[when]
            self.assertEqual(got['connected'], ['claude'], when)
            self.assertEqual(got['sel'], ['claude'], when)
            self.assertEqual(got['label'], 'Connected ✓ · Claude account', when)
            self.assertEqual((got['next2'], got['disabled'], got['keeping']), ('Keep Claude', False, True), when)
            self.assertEqual(got['starts'], 0, f'{when}: a new Claude sign-in started')
            self.assertEqual((got['other'], got['otherIn'], got['otherText']),
                             (True, 'claude', 'Sign in with another account'), when)

    def test_sign_in_with_another_account_starts_exactly_one_sign_in(self):
        out = self.run_page(self.CLAUDE + """
brainStep(false); $('#conn2Other').click(); out.after = look()
""")
        self.assertEqual(out['after']['starts'], 1)
        self.assertFalse(out['after']['keeping'])
        self.assertEqual(out['after']['next2'], 'Connect')
        self.assertFalse(out['after']['other'])

    def test_another_brain_works_as_before_and_coming_back_keeps_again(self):
        out = self.run_page(self.CLAUDE + """
brainStep(false); $('.choice[data-kind="chatgpt"]').click(); out.chatgpt = look()
$('.choice[data-kind="claude"]').click(); out.claude = look()
""")
        self.assertEqual(out['chatgpt']['starts'], 1)   # ChatGPT's own sign-in, as before
        self.assertFalse(out['chatgpt']['keeping'])
        self.assertFalse(out['chatgpt']['other'])
        self.assertEqual((out['claude']['starts'], out['claude']['next2']), (1, 'Keep Claude'))

    def test_chatgpt_and_a_key_are_kept_the_same_way(self):
        out = self.run_page("""
state = { verified: true, brain: { kind: 'chatgpt', label: 'ChatGPT account' } }
brainStep(false); out.chatgpt = look(); $('#conn2Other').click(); out.again = look()
state = { verified: true, brain: { kind: 'apikey', provider: 'anthropic', label: 'Anthropic key' } }
brainStep(false); out.key = look(); out.keyLabel = $('.choice[data-kind="apikey"] > div > span').textContent
$('#conn2Other').click(); out.keyOpen = $('#sub-apikey').classList.contains('show')
""")
        self.assertEqual((out['chatgpt']['next2'], out['chatgpt']['starts']), ('Keep ChatGPT', 0))
        self.assertEqual(out['again']['starts'], 1)
        self.assertEqual((out['key']['next2'], out['key']['otherText']), ('Keep Anthropic key', 'Use another key'))
        self.assertEqual(out['keyLabel'], 'Connected ✓ · Anthropic key')
        self.assertTrue(out['keyOpen'], 'Use another key opens the key field, as before')

    def test_a_refused_brain_or_an_install_still_running_offers_nothing_to_keep(self):
        out = self.run_page(self.CLAUDE + """
brainStep(false); brainStep(true); out.fresh = look()
$('.choice[data-kind="claude"]').click(); out.freshTap = look()
preboot = true; brainStep(false); out.preboot = look()
""")
        self.assertEqual(out['fresh']['connected'], [])
        self.assertEqual(out['fresh']['label'], 'Use your existing Claude plan.')
        self.assertEqual(out['freshTap']['starts'], 1)   # refused: sign in again, as before
        self.assertEqual(out['preboot']['connected'], [])

    def test_wait_line_says_what_happens_then_that_it_is_slow(self):
        out = self.run_page(self.CLAUDE + """
const timers = []; globalThis.setTimeout = (f, ms) => { timers.push([f, ms]); return timers.length }
globalThis.clearTimeout = () => {}
applying('Claude'); out.during = [$('#wait2').textContent, $('#wait2').classList.contains('hidden')]
timers.at(-1)[0](); out.slow = $('#wait2').textContent; out.ms = timers.at(-1)[1]
applied({ starting: true }); out.after = [$('#wait2').classList.contains('hidden'), slowStart]
""")
        self.assertEqual(out['during'], ['Starting Merlin with Claude… this can take a minute or two.', False])
        self.assertEqual(out['slow'], 'Merlin is taking longer than usual to start. Still trying…')
        self.assertLessEqual(out['ms'], 120000)
        self.assertEqual(out['after'], [True, True])


class KeepBrainWiring(unittest.TestCase):
    """The parts that tie the helpers to the steps."""

    def test_keep_goes_to_the_wake_up_step_without_a_new_check(self):
        click = between("$('#next2').addEventListener('click', async () => {", "if (brainKind === 'private')")
        self.assertIn("if (keeping()) { stopCodex(); slowStart = false; show(3, { keep: true }); return }", click)
        show = between('function show(step, opts = {}) {', '\n}\n')
        self.assertIn('if (step === 2) brainStep(opts.fresh)', show)
        self.assertIn("if (step === 3 && (awake || opts.keep) && state.verified) awakeAgain()", show)
        self.assertIn('wokeElsewhere()', between('function awakeAgain() {', '\n}\n'))

    def test_refused_out_of_usage_and_no_plan_sign_in_again(self):
        self.assertIn('show(2, { fresh: true })', between('function brainRefused(', '\n}\n'))
        self.assertIn('show(2, { fresh: true })', between('function changeAccount(', '\n}\n'))
        self.assertIn("$('#next3').onclick = () => show(2, { fresh: true })", PAGE)

    def test_every_brain_says_what_happens_while_it_is_applied(self):
        self.assertIn("applying('Claude')", between('async function connectClaude() {', '\n}\n'))
        self.assertIn("applying('Tinfoil')", PAGE)
        self.assertIn("applying('ChatGPT')", between('async function pollCodex(', '\n}\n'))
        self.assertIn("applying($('#provider').selectedOptions[0]?.textContent || 'your key')", PAGE)
        self.assertIn("$('#l3').textContent = slowStart ? slowWords() : ''", between('async function verify() {', '\n}\n'))


def load_server():
    spec = importlib.util.spec_from_file_location('setup_server_keep', HERE.parent / 'server.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SlowHermesStart(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.server = load_server()
        self.patches = [patch.object(self.server, 'ROOT', root), patch.object(self.server, 'STATE_PATH', root / 'setup.json'),
                        patch.object(self.server, 'PORTRAIT_PATH', root / 'portrait')]
        for p in self.patches:
            p.start()
        self.server.save_state(name='Merlin')

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def test_restart_hermes_says_whether_hermes_came_back(self):
        for ready in (True, False):
            async def wait(timeout=60, ready=ready):
                return ready
            with patch.object(self.server, 'docker', return_value=''), \
                 patch.object(self.server, 'engine', return_value='hermes'), \
                 patch.object(self.server, 'wait_hermes_ready', side_effect=wait):
                self.assertIs(asyncio.run(self.server.restart_hermes()), ready)

    def test_a_brain_saved_while_hermes_is_still_starting_says_so(self):
        for ready, starting in ((False, True), (True, False)):
            res = self.server.brain_applied(ready)
            body = json.loads(res.body)
            self.assertEqual(res.status, 200)
            self.assertIs(body['starting'], starting)
            self.assertEqual(body['name'], 'Merlin')

    def test_every_brain_post_answers_through_brain_applied(self):
        src = (HERE.parent / 'server.py').read_text()
        self.assertEqual(len(re.findall(r'return brain_applied\(await restart_hermes\(\)\)', src)), 4)
        self.assertNotRegex(src, r'\n\s+await restart_hermes\(\)\n\s+return web\.json_response\(public_state\(\)\)')
        self.assertIn('_codex["starting"] = ready is False', src)


if __name__ == '__main__':
    unittest.main()
