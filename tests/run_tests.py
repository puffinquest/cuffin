#!/usr/bin/env python3
"""End-to-end checks for Cuffin's Word Quest. Run after every change, before pushing:

    python3 tools/build.py && python3 tests/run_tests.py

What it does:
- copies the built game (app.js, index.html, sw.js, img, audio, icons) to a temporary folder,
  adds a test hook (window.__ev) to the copy only, and serves it on localhost
- BLOCKS every Firebase/Google request, so the family's real data is never touched
- plays real matches through the UI on an iPhone SE-sized screen, and checks the rules
  that matter (word counts, Rabbit words kept separate, new words keep coming, etc.)

Needs Python Playwright with Chromium (pre-installed in Claude's workspace).
Exit code 0 = all passed. Screenshots of failures go to tests/out/.
"""
import contextlib, functools, http.server, json, os, pathlib, random, re, shutil, socket, sys, tempfile, threading, traceback

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / 'tests' / 'out'
SE = dict(viewport={'width': 375, 'height': 647}, device_scale_factor=2, has_touch=True, is_mobile=True)
IPAD = dict(viewport={'width': 820, 'height': 1180}, device_scale_factor=2, has_touch=True, is_mobile=True)
results = []


def check(name, ok, detail=''):
    results.append((name, bool(ok), detail))
    print(('  PASS ' if ok else '  FAIL ') + name + (('  [' + str(detail)[:300] + ']') if detail and not ok else ''))


# ---------- serve a hooked copy of the built game ----------
def make_site():
    d = pathlib.Path(tempfile.mkdtemp(prefix='cuffin-test-'))
    for f in ('app.js', 'index.html', 'sw.js', 'manifest.webmanifest'):
        shutil.copy(ROOT / f, d / f)
    for sub in ('img', 'audio', 'icons'):
        if (ROOT / sub).exists():
            shutil.copytree(ROOT / sub, d / sub)
    js = (d / 'app.js').read_text(encoding='utf-8')
    i = js.rindex('})();')
    (d / 'app.js').write_text(js[:i] + 'window.__ev = s => eval(s);\n' + js[i:], encoding='utf-8')
    return d


def serve(d):
    s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    handler = functools.partial(Quiet, directory=str(d))
    httpd = http.server.ThreadingHTTPServer(('127.0.0.1', port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, 'http://127.0.0.1:%d/index.html' % port


def block(route):
    u = route.request.url
    if any(k in u for k in ('gstatic', 'googleapis', 'firebase', 'fonts.g')):
        return route.abort()
    return route.continue_()


def new_page(browser, url, dev=SE):
    ctx = browser.new_context(**dev)
    pg = ctx.new_page()
    pg.route('**/*', block)
    pg.emulate_media(reduced_motion='reduce')
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(url); pg.wait_for_timeout(2500)
    return pg, errs


def ev(pg, s):
    return pg.evaluate('s => window.__ev(s)', s)


def clear_overlays(pg):
    ev(pg, "document.querySelectorAll('.celeb,.stopov,.sheet,.scrim').forEach(e => e.remove()); 1")


def existing_player(pg):
    """An existing player like Aaron: played before, about half the main words mastered, some due. Saved and reloaded so school packs apply."""
    ev(pg, r"""(() => {
      S.intro = true; S.stats.answered = 500; S.lastVisit = { d:today(), a:0, m:0, w:0, c:0 };
      localStorage.setItem(KEY, JSON.stringify(S)); return 1; })()""")
    pg.reload(); pg.wait_for_timeout(2500)
    ev(pg, r"""(() => {
      const add = (n) => { const x = new Date(today()); x.setDate(x.getDate() + n); return x.toISOString().slice(0, 10); };
      const it = mainItems(); S.prog = S.prog || {};
      it.forEach((x, i) => { const r = rec(x);
        if (i % 2 === 0) Object.assign(r, { seen:8, right:7, miss:1, streak:4, m:true, md:add(-20), last:add(-(i % 9)), ty:['w2m','m2w'], dy:[add(-30), add(-29)], iv:8, due:add((i % 7) - 3) });
        else if (i % 37 === 1) Object.assign(r, { seen:3, right:2, miss:1, streak:1, last:add(-1), due:today(), iv:1 });
      });
      const last = SCHOOL_PACKS[SCHOOL_PACKS.length - 1].d;
      S.rabbitNews = { d:last, on:today(), v:2 }; S.book = { next:[] }; S.settings.sound = true;
      S.twist2 = today(); S.effort = { from:today(), checked:today(), miss:{} };   // the Mirror twist has its own test
      localStorage.setItem(KEY, JSON.stringify(S)); return 1; })()""")
    pg.reload(); pg.wait_for_timeout(2500)
    clear_overlays(pg); ev(pg, 'home(); 1'); pg.wait_for_timeout(500)


# ---------- play a match through the UI ----------
def play(pg, kind, maxsteps=400):
    """Answers questions the way a child would (mostly right). Returns (log, final screen, words that were Rabbit words)."""
    log, rabbit_seen = [], []
    if kind == 'mixed': pg.locator('button.kick:visible').first.click()
    elif kind == 'rabbit': pg.locator('button.rabhome:visible').first.click()
    else: ev(pg, "startRound('%s'); 1" % kind)
    pg.wait_for_timeout(1200)
    vis = lambda sel: pg.locator(sel + ':visible').count() > 0
    for _ in range(maxsteps):
        scr = ev(pg, 'screen')
        if scr in ('summary', 'home', 'ceremony'):
            break
        if scr == 'bookcheck' and vis('.pitch input:not([disabled])'):
            w = ev(pg, "(() => { const t = document.body.innerText.match(/“([^”]+)”/); if (!t) return ''; const x = allItems().find(y => (y.card ? info(y.w).m : y.m) === t[1]); return x ? x.w : ''; })()")
            pg.locator('.pitch input:visible').first.fill(w or 'xx'); pg.locator('button:visible:has-text("Check")').last.click(timeout=3000)
            pg.wait_for_timeout(700); continue
        if scr != 'round':
            k = pg.locator('button:visible:not([disabled])')
            cand = [i for i in range(k.count()) if k.nth(i).inner_text().strip() and 'End' not in k.nth(i).inner_text()]
            if cand: k.nth(cand[-1]).click(timeout=3000)
            pg.wait_for_timeout(900); continue
        if vis('.stopov'):   # the book STOP card: wait for the pencil timer, then pinky-promise "yes" (never "Not yet", which restarts the timer)
            b = pg.locator('.stopov button.kick:visible:not([disabled])')
            if b.count(): b.first.click(timeout=3000)
            pg.wait_for_timeout(900); continue
        sh = pg.locator('.sheet:visible button:visible:not([disabled])')
        if sh.count():
            sh.last.click(timeout=3000); pg.wait_for_timeout(600); continue
        nb = pg.locator('button:visible').filter(has_text=re.compile(r'^\s*(Next question|Full time|📓 Book time|Book time)'))
        if nb.count(): nb.last.click(); pg.wait_for_timeout(600); continue
        wr = pg.locator('button:visible:not([disabled])', has_text='written it')
        if wr.count(): wr.first.click(); pg.wait_for_timeout(600); continue
        if pg.locator('button:visible', has_text='Keep writing').count(): pg.wait_for_timeout(900); continue
        cur = json.loads(ev(pg, "JSON.stringify((() => { const q = R && R.queue && R.queue[R.idx]; return q ? { w:q.w.w, m:q.w.card ? info(q.w.w).m : q.w.m, rab:isRabbitItem(q.w) } : {}; })())"))
        if not cur:
            pg.wait_for_timeout(500); continue
        if cur.get('rab'): rabbit_seen.append(cur['w'])
        right = random.random() < .85
        if vis('#spellin'):
            log.append('spell'); pg.fill('#spellin', cur['w'] if right else 'zzz'); pg.locator('form.spell button[type=submit]').click()
        elif vis('.tile'):
            log.append('scram')
            for ch in cur['w']:
                t = pg.locator('.tile:not([disabled])', has_text=ch)
                c = [i for i in range(t.count()) if t.nth(i).inner_text() == ch]
                (t.nth(c[0]) if c else pg.locator('.tile:not([disabled])').first).click()
        elif vis('.sayopt:not([disabled])'):
            log.append('say'); pg.locator('.sayopt:not([disabled])').nth(random.randrange(3)).click(); pg.wait_for_timeout(200); pg.locator('button:has-text("Check")').click()
        elif vis('button:has-text("I KNOW IT"):not([disabled])'):
            log.append('card'); pg.locator('button:has-text("I KNOW IT")').click(timeout=3000)
        elif vis('.ans:not([disabled])'):
            log.append('choice'); a = pg.locator('.ans:not([disabled])')
            ts = [a.nth(i).get_attribute('data-t') for i in range(a.count())]
            good = [i for i, t in enumerate(ts) if t and (t.lower() == cur['w'].lower() or t == cur['m'])]
            a.nth(good[0] if good and right else random.randrange(a.count())).click()
        else:
            b = pg.locator('button:visible:not([disabled])')
            log.append('other')
            if b.count(): b.last.click()
        pg.wait_for_timeout(500)
    pg.wait_for_timeout(800)
    return log, ev(pg, 'screen'), rabbit_seen


def overflow(pg):
    return ev(pg, "document.documentElement.scrollWidth > innerWidth + 1")


# ---------- the checks ----------
def run(browser, url):
    print('\n1. Loads cleanly')
    for name, dev in (('SE', SE), ('iPad', IPAD)):
        pg, errs = new_page(browser, url, dev)
        check('%s: the game starts (welcome or home screen)' % name, ev(pg, 'typeof screen') == 'string' and ev(pg, 'screen') not in ('', None) and pg.locator('button:visible').count() > 0, ev(pg, 'screen'))
        check('%s: no sideways scrolling' % name, not overflow(pg))
        check('%s: no JS errors on load' % name, not errs, errs)
        pg.close()

    pg, errs = new_page(browser, url)
    existing_player(pg)
    print('\n2. Word lists')
    stamp = ev(pg, 'APPV'); html = (ROOT / 'index.html').read_text(encoding='utf-8'); sw = (ROOT / 'sw.js').read_text(encoding='utf-8')
    check('the same version stamp in app.js, index.html and sw.js', ('app.js?v=' + stamp) in html and ('cuffin-' + stamp) in sw, stamp)
    newest = ev(pg, 'JSON.stringify(SCHOOL_PACKS[SCHOOL_PACKS.length - 1].rows.map(r => r[0]))')
    check("the newest spelling list's words are in the game as Rabbit words", ev(pg, 'SCHOOL_PACKS[SCHOOL_PACKS.length - 1].rows.every(r => rabbitItems().some(x => norm(x.w) === norm(r[0])))'), newest)
    packs = ev(pg, 'SCHOOL_PACKS.reduce((n, p) => n + p.rows.length, 0)')
    check('main (Leader) words = 242', ev(pg, 'mainItems().length') == 242, ev(pg, 'mainItems().length'))
    check('every school-list word is a Rabbit word (%d)' % packs, ev(pg, 'rabbitItems().length') == packs, ev(pg, 'rabbitItems().length'))
    check('no duplicate words', ev(pg, 'new Set(allItems().map(pk)).size === allItems().length'))
    check('every Rabbit word has a meaning and a sentence', ev(pg, 'rabbitItems().every(x => x.m && x.s)'))
    pg.reload(); pg.wait_for_timeout(2500)
    check('reloading adds no duplicates', ev(pg, 'rabbitItems().length') == packs)
    # a device that already picked up a list must still get words added to that list later
    ev(pg, "(() => { const w = norm(SCHOOL_PACKS[SCHOOL_PACKS.length - 1].rows.slice(-1)[0][0]); S.words = S.words.filter(x => norm(x.w) !== w); localStorage.setItem(KEY, JSON.stringify(S)); return 1; })()")
    pg.reload(); pg.wait_for_timeout(2500)
    check('words added to a list later still reach devices that already had it', ev(pg, 'rabbitItems().length') == packs, ev(pg, 'rabbitItems().length'))
    check('every word has 2 pronunciation options', ev(pg, 'allItems().every(x => { const p = PRON[norm(x.w)]; return p && p.length === 2 && p[0][0] !== p[1][0]; })'),
          ev(pg, 'allItems().filter(x => { const p = PRON[norm(x.w)]; return !(p && p.length === 2); }).map(x => x.w).join(",")'))
    check('every story has 4 story questions', ev(pg, 'STORIES.every(s => (STORY_Q[s.t] || []).length === 4)'))

    print('\n3. Which words each kind of match uses (300 simulated matches each)')
    sim = json.loads(ev(pg, r"""JSON.stringify((() => {
      const out = {}; const isNew = x => { const r = peek(x); return !r || !r.seen; };
      for (const kind of ['mixed', 'rabbit', 'tricky', 'cards']){
        let rab = 0, nonRab = 0, minNew = 99, n = 0;
        for (let k = 0; k < 300; k++){ R = null; try { startRound2(kind); } catch (e) { out[kind] = 'ERR ' + e; break; }
          if (!R || !R.queue) continue; n++;
          R.queue.forEach(q => isRabbitItem(q.w) ? rab++ : nonRab++);
          minNew = Math.min(minNew, R.queue.filter(q => isNew(q.w)).length); }
        if (typeof out[kind] !== 'string') out[kind] = { rab, nonRab, minNew, n };
        R = null; document.querySelectorAll('.celeb,.stopov,.sheet,.scrim').forEach(e => e.remove());
      }
      home(); return out; })())"""))
    check('Kick Off never includes Rabbit words', isinstance(sim['mixed'], dict) and sim['mixed']['rab'] == 0, sim['mixed'])
    check('Kick Off always has at least 4 new words (few words in progress)', isinstance(sim['mixed'], dict) and sim['mixed']['minNew'] >= 4, sim['mixed'])
    check('Stop the Rabbit only uses Rabbit words', isinstance(sim['rabbit'], dict) and sim['rabbit']['nonRab'] == 0 and sim['rabbit']['rab'] > 0, sim['rabbit'])
    check('Training never includes Rabbit words', not isinstance(sim['tricky'], dict) or sim['tricky']['rab'] == 0, sim['tricky'])
    check('Cards match never includes Rabbit words', isinstance(sim['cards'], dict) and sim['cards']['rab'] == 0, sim['cards'])
    clear_overlays(pg); ev(pg, 'home(); 1'); pg.wait_for_timeout(600)

    print('\n4. Real matches through the screen (iPhone SE size)')
    before = json.loads(ev(pg, 'JSON.stringify({ fish:S.points, mirror:S.race.mf, carrots:S.carrots || 0, rounds:(S.rounds || []).length })'))
    log, end, rab = play(pg, 'mixed')
    OUT.mkdir(exist_ok=True); pg.screenshot(path=str(OUT / 'kickoff_end.png'))
    check('Kick Off plays to full time', end in ('summary', 'ceremony'), (end, log[-5:]))
    check('Kick Off showed no Rabbit words', not rab, rab)
    check('full-time screen fits (no sideways scroll)', not overflow(pg))
    after = json.loads(ev(pg, 'JSON.stringify({ fish:S.points, mirror:S.race.mf, carrots:S.carrots || 0, rounds:(S.rounds || []).length })'))
    check('the match was recorded', after['rounds'] > before['rounds'], (before, after))
    clear_overlays(pg); ev(pg, 'home(); 1'); pg.wait_for_timeout(600)

    fish0 = json.loads(ev(pg, 'JSON.stringify([S.points, S.race.mf, S.carrots || 0])'))
    log, end, rab = play(pg, 'rabbit')
    pg.screenshot(path=str(OUT / 'rabbit_end.png'))
    fish1 = json.loads(ev(pg, 'JSON.stringify([S.points, S.race.mf, S.carrots || 0])'))
    check('Stop the Rabbit plays to full time', end == 'summary', (end, log[-5:]))
    check('Stop the Rabbit pays no fish and leaves the Mirror alone', fish1[0] == fish0[0] and fish1[1] == fish0[1], (fish0, fish1))
    check('Stop the Rabbit pays carrots', fish1[2] > fish0[2], (fish0, fish1))
    clear_overlays(pg); ev(pg, 'home(); 1'); pg.wait_for_timeout(600)

    log, end, rab = play(pg, 'tricky')
    check('Training plays to the end (or says nothing is tricky)', end in ('summary', 'home'), (end, log[-5:]))
    check('Training showed no Rabbit words', not rab, rab)
    clear_overlays(pg); ev(pg, 'home(); 1'); pg.wait_for_timeout(600)

    print('\n5. Screens')
    for name, js in (('Progress', 'progress()'), ('Trophies', 'trophies()'), ('Grown-ups', 'parentOK = true; grownups()')):
        try:
            ev(pg, js + '; 1'); pg.wait_for_timeout(700)
            check('%s opens without sideways scroll' % name, not overflow(pg))
        except Exception as e:
            check('%s opens' % name, False, e)
        clear_overlays(pg)
    ev(pg, 'home(); 1'); pg.wait_for_timeout(500)
    try:
        ev(pg, 'storyTime(() => home()); 1'); pg.wait_for_timeout(800)
        pg.locator('text=Questions →').click(); pg.wait_for_timeout(500)
        n = ev(pg, "(() => { const m = (document.querySelector('.eyebrow') || {}).innerText || ''; const r = m.match(/OF (\\d+)/); return r ? +r[1] : 0; })()")
        check('a story gives 5 questions', n == 5, n)
    except Exception as e:
        check('story quiz opens', False, e)
    clear_overlays(pg); ev(pg, 'home(); 1')

    print('\n6. One soundtrack at a time')
    ev(pg, r"""(() => { S.settings.sound = true; S.settings.music = true; S.settings.cvoice = true; S.settings.mvoice = true;
      window.__clips = []; const A0 = window.__A0 || window.Audio; window.__A0 = A0;
      window.Audio = function (u){ const a = new A0(u); window.__clips.push({ u, a }); return a; }; return 1; })()""")
    ev(pg, "SND.prime(); VOICE.stop(); VOICE.play('c01'); SND.tune('anthem'); 1"); pg.wait_for_timeout(1200)
    started = ev(pg, "window.__clips.length")
    check('(the test voice line really was playing first)', ev(pg, "(() => { const c = window.__clips[window.__clips.length - 1]; return !!c && c.a.currentTime > 0 && !c.a.ended && !c.a.paused; })()"))
    ev(pg, "progress(); 1"); pg.wait_for_timeout(300)
    check('a voice line from the last screen stops when the screen changes', started >= 1 and ev(pg, "window.__clips[window.__clips.length - 1].a.paused"), started)
    check('a music jingle from the last screen stops when the screen changes', not ev(pg, 'SND.tuneOn()'))
    ev(pg, "VOICE.play('c02'); home(); 1"); pg.wait_for_timeout(300)
    check('a voice line started for the new screen keeps playing', ev(pg, "(() => { const c = window.__clips[window.__clips.length - 1]; return c.u.includes('c02') && !c.a.paused; })()"), ev(pg, "window.__clips.map(c => c.u.split('/').pop() + ':' + c.a.paused).join(',')"))
    n0 = ev(pg, "window.__clips.length")
    ev(pg, "VOICE.stop(); VOICE.later('c03', 1200); 1"); pg.wait_for_timeout(600)   # a line set to start 1.2s after an answer...
    ev(pg, "progress(); 1"); pg.wait_for_timeout(1100)                               # ...but he taps on after 0.6s
    check("a delayed voice line from the last screen never starts after a screen change", ev(pg, "window.__clips.length") == n0, ev(pg, "window.__clips.slice(%d).map(c => c.u.split('/').pop()).join(',')" % n0))
    ev(pg, "VOICE.stop(); window.Audio = window.__A0; 1")
    clear_overlays(pg); ev(pg, 'home(); 1')

    print('\n7. The Mirror: secret-training twist and the 5-days-a-week rule')
    before = json.loads(ev(pg, 'JSON.stringify({ A:S.points, mf:S.race.mf, aM:masteredCount(), mm:S.race.mm })'))
    ev(pg, 'delete S.twist2; home.twistShown = false; home.recapDone = false; S.lastVisit = Object.assign({}, S.lastVisit || visitSnap(), { d:addDays(today(), -1) }); save(); home(); 1')   # a new day: the twist is the opening story
    seen = False
    for _ in range(20):
        pg.wait_for_timeout(500)
        if pg.locator('.ball').count(): pg.locator('.ball').first.dispatch_event('click')
        if 'SECRET TRAINING' in pg.locator('body').inner_text().upper(): seen = True; break
    check('the secret-training news shows once', ev(pg, 'screen') == 'chapter' and seen, ev(pg, 'screen'))
    if pg.locator('.ball').count(): pg.locator('.ball').dispatch_event('click'); pg.wait_for_timeout(800)
    check('the twist replaces that day\'s chapter as the opening story', 'MATCH REPORT' not in pg.locator('body').inner_text().upper() and ev(pg, 'home.recapDone') is True)
    tw = json.loads(ev(pg, 'JSON.stringify({ A:S.points, mf:S.race.mf, aM:masteredCount(), mm:S.race.mm, t:!!S.twist2 })'))
    check('after the twist the Mirror is 30+ fish ahead', tw['t'] and tw['mf'] - tw['A'] >= 30, tw)
    check('after the twist the Mirror is ahead on words', tw['mm'] > tw['aM'], tw)
    pg.reload(); pg.wait_for_timeout(2500); clear_overlays(pg); ev(pg, 'home(); 1'); pg.wait_for_timeout(600)
    again = json.loads(ev(pg, 'JSON.stringify({ mf:S.race.mf, mm:S.race.mm, scr:screen })'))
    check('the twist happens only once', again['mf'] == tw['mf'] and again['mm'] == tw['mm'] and 'SECRET TRAINING' not in pg.locator('body').inner_text().upper(), again)
    clear_overlays(pg); ev(pg, 'R = null; home.recapDone = true; S.lastVisit = visitSnap(); save(); home(); 1'); pg.wait_for_timeout(500)
    lead0 = tw['mf'] - tw['A']
    ev(pg, r"""(() => { window.__guess = 0; new MutationObserver(() => { if (/Mirror: “[^”]*” [✓✗]/.test(document.body.innerText) || document.querySelector('.mtag')) window.__guess++; }).observe(document.body, { childList:true, subtree:true, characterData:true }); return 1; })()""")   # after the reload
    secs0 = ev(pg, 'playSecs(today())')
    log, end, rab = play(pg, 'mixed')
    st = json.loads(ev(pg, 'JSON.stringify({ A:S.points, mf:S.race.mf })'))
    check("the Mirror's own play doesn't grow his training lead (Aaron wins it back)", st['mf'] - st['A'] <= lead0, (lead0, st))
    check('time spent answering is counted', ev(pg, 'playSecs(today())') > secs0, (secs0, ev(pg, 'playSecs(today())')))
    check("answer screens don't show the Mirror's guesses", ev(pg, 'window.__guess') == 0, ev(pg, 'window.__guess'))
    clear_overlays(pg); ev(pg, 'home(); 1'); pg.wait_for_timeout(500)
    eff = json.loads(ev(pg, r"""JSON.stringify((() => {
      const save0 = { e:S.effort, p:S.playSec, mf:S.race.mf, mm:S.race.mm, A:S.points, cb:S.comeback, cu:S.comebackUsed };
      S.race.mf = S.points - 50; S.race.mm = Math.max(0, masteredCount() - 20);   // start well behind, so caps don't hide the numbers
      const mf0 = S.race.mf, mm0 = S.race.mm;
      S.effort = { from:'2026-01-05', checked:'2026-01-05', miss:{} }; S.playSec = { '2026-01-05':{ a:300, b:200 }, '2026-01-09':{ a:100 } };
      SIMDAY = '2026-01-10'; const r1 = checkEffort(); const r1b = checkEffort();
      const mf1 = S.race.mf, mm1 = S.race.mm;
      SIMDAY = '2026-01-13'; const r2 = checkEffort();
      const out = { r1, r1b, r2, df1:mf1 - mf0, dw1:mm1 - mm0, df2:S.race.mf - mf1, comeback:comebackDue() };
      SIMDAY = null; S.effort = save0.e; S.playSec = save0.p; S.race.mf = save0.mf; S.race.mm = save0.mm; S.comeback = save0.cb; S.comebackUsed = save0.cu;
      return out; })())"""))
    check('two devices are added together for the 7 minutes (300s + 200s = active)', eff['r1'] and eff['r1']['missed'] == 4, eff)
    check('missing 4 days in a week: 2 free, 2 cost 15 fish + 1 word each', eff['df1'] == 30 and eff['dw1'] == 2, eff)
    check('checking twice on the same day changes nothing', eff['r1b'] is None, eff)
    check('next week starts fresh (Mon miss is free, last weekend still counted)', eff['r2'] and eff['r2']['missed'] == 3 and eff['df2'] == 30, eff)
    check('a missed day earns the double-fish comeback', eff['comeback'], eff)
    cb = json.loads(ev(pg, r"""JSON.stringify((() => { S.comeback = today(); S.comebackUsed = ''; R = null; startRound2('mixed'); const on = !!R.comeback; R = null; startRound2('rabbit'); const rab = !!R.comeback; R = null; document.querySelectorAll('.celeb,.stopov,.sheet,.scrim').forEach(e => e.remove()); home(); return { on, rab }; })())"""))
    check('comeback bonus is on for the next Kick Off (not Rabbit matches)', cb['on'] and not cb['rab'], cb)
    log, end, rab = play(pg, 'mixed')
    check('the comeback bonus is used up after one full match', end not in ('summary', 'ceremony') or not ev(pg, 'comebackDue()'), (end, ev(pg, 'S.comeback'), ev(pg, 'S.comebackUsed')))
    clear_overlays(pg); ev(pg, 'home(); 1'); pg.wait_for_timeout(500)
    endz = json.loads(ev(pg, r"""JSON.stringify((() => { const s0 = JSON.stringify(S.prog); mainItems().forEach(x => Object.assign(rec(x), { seen:5, right:5, streak:4, m:true, wob:false, md:today() })); S.race.mf = S.points + 60; S.race.mm = masteredCount() + 8; raceFix(); const o = { A:S.points, mf:S.race.mf, aM:masteredCount(), mm:S.race.mm }; S.prog = JSON.parse(s0); return o; })())"""))
    check('in the final words Aaron is always ahead, so Cuffin wins', endz['mf'] < endz['A'] and endz['mm'] < endz['aM'], endz)
    m = json.loads(ev(pg, r"""JSON.stringify((() => { const a = JSON.parse(JSON.stringify(S)), r = JSON.parse(JSON.stringify(S)); a.playSec = { '2026-02-02':{ ipad:200 } }; r.playSec = { '2026-02-02':{ phone:250 } }; a.effort = { from:'2026-01-01', checked:'2026-02-03', miss:{ '2026-02-02':1 } }; r.effort = { from:'2026-01-05', checked:'2026-02-01', miss:{ '2026-02-02':2 } }; const o = mergeStates(a, r, null); return { p:o.playSec['2026-02-02'], e:o.effort }; })())"""))
    check('syncing keeps both devices\' minutes and the latest effort check', m['p'] == {'ipad':200, 'phone':250} and m['e']['checked'] == '2026-02-03' and m['e']['miss']['2026-02-02'] == 2, m)
    dd = json.loads(ev(pg, r"""JSON.stringify((() => {
      const keep = JSON.stringify(S); S.race.mf = S.points - 50; S.race.mm = Math.max(0, masteredCount() - 20);
      S.effort = { from:'2026-03-02', checked:'2026-03-02', miss:{}, pen:{} }; S.playSec = {};
      const base = JSON.parse(JSON.stringify(S)); base.pen = {};
      SIMDAY = '2026-03-06'; checkEffort(); const a = JSON.parse(JSON.stringify(S));
      S = JSON.parse(JSON.stringify(base)); delete S.pen; checkEffort(); const r = JSON.parse(JSON.stringify(S)); for (const k in r.effort.pen) r.effort.pen[k][2] = 'other-device';
      const o = mergeStates(a, r, base);
      const same = mergeStates(a, JSON.parse(JSON.stringify(a)), base);   // the same device's charge seen on both sides (an upload that timed out): kept
      S = JSON.parse(JSON.stringify(a)); SIMDAY = '2026-03-04'; const back = checkEffort(); SIMDAY = '2026-03-06'; const fwd = checkEffort();
      const out = { one:a.race.mf - base.race.mf, merged:o.race.mf - base.race.mf, onew:a.race.mm - base.race.mm, mergedw:o.race.mm - base.race.mm, back, fwd, mfAfter:S.race.mf - a.race.mf, same:same.race.mf - base.race.mf };
      SIMDAY = null; S = JSON.parse(keep); return out; })())"""))
    check('two devices charging the same missed days before a sync: counted once', dd['one'] == 30 and dd['merged'] == 30 and dd['mergedw'] == dd['onew'], dd)
    check('the same device\'s charge seen twice is not taken back', dd['same'] >= 30, dd)
    check("a clock going backwards doesn't charge days twice", dd['back'] is None and dd['mfAfter'] == 0, dd)
    nw = ev(pg, r"""(() => { const keep = JSON.stringify(S); S.effort = { from:today(), checked:today(), miss:{} }; S.rabbitNews = Object.assign({}, S.rabbitNews || {}, { on:today() }); home(); document.querySelectorAll('.celeb,.stopov,.sheet,.scrim').forEach(e => e.remove()); S.points = 0; S.prog = {}; delete S.twist2; home.twistShown = false; home(); const out = screen !== 'chapter' && !!S.twist2 ? true : screen + ' ' + S.twist2; S = JSON.parse(keep); home(); return out; })()""")
    check('a brand-new player never sees the secret-training twist', nw is True, nw)
    clear_overlays(pg); ev(pg, 'home(); 1')

    sk = ev(pg, r"""(() => { const keep = { t:S.twist2, mf:S.race.mf, mm:S.race.mm }; delete S.twist2; let done = false; mirrorTwist(() => { done = true; }); const b = document.querySelector('.bcast .skip'); if (b) b.click(); const out = { done, t:!!S.twist2 }; S.twist2 = keep.t; S.race.mf = keep.mf; S.race.mm = keep.mm; return JSON.stringify(out); })()""")
    check('skipping the story on its first screen still counts it as seen', json.loads(sk) == {'done':True, 't':True}, sk)
    clear_overlays(pg); ev(pg, 'R = null; home.recapDone = true; home(); 1'); pg.wait_for_timeout(500)

    print('\n7b. A newer version is loaded on Home, never mid-match')
    ev(pg, r"""(() => { window.__mark = 1; localStorage.removeItem('cuffin-upd'); const f0 = window.fetch; window.fetch = (u, o) => /sw\.js/.test(String(u)) ? Promise.resolve(new Response("const VER = 'cuffin-0123456789';")) : f0(u, o); return 1; })()""")
    pg.locator('button.kick:visible').first.click(); pg.wait_for_timeout(1500)
    ev(pg, 'UPD.on = true; UPD.at = 0; checkUpdate(); 1'); pg.wait_for_timeout(3500)
    check('no reload in the middle of a match', ev(pg, 'window.__mark') == 1 and ev(pg, 'UPD.want') is True, ev(pg, 'screen'))
    ev(pg, 'quitMatch ? quitMatch() : 0; 1'); pg.wait_for_timeout(500); clear_overlays(pg)
    try:
        with pg.expect_navigation(timeout=8000):
            ev(pg, 'R = null; home(); 1')
        reloaded = True
    except Exception as e:
        reloaded = False
    pg.wait_for_timeout(2500)
    check('back on Home the newer version is loaded', reloaded, ev(pg, 'screen'))
    clear_overlays(pg); ev(pg, 'home.recapDone = true; home(); 1'); pg.wait_for_timeout(500)

    print('\n8. Rabbit news for a new spelling list')
    ev(pg, "S.rabbitNews = { d:'2000-01-01', on:'2000-01-01', v:2 }; save(); home.rabbitShown = false; 1")
    pg.reload(); pg.wait_for_timeout(2500)
    clear_overlays(pg)   # the test copy has no family code, so a "join the family" sheet opens first; Aaron's devices are already joined
    ev(pg, 'home(); 1'); pg.wait_for_timeout(1200)
    check('the "He\'s back" news shows for a new list', ev(pg, 'screen') == 'chapter' and 'BREAKING NEWS' in pg.locator('body').inner_text().upper(), ev(pg, 'screen'))
    blocked = pg.evaluate("() => fetch('https://firestore.googleapis.com/').then(() => 'reached', () => 'blocked')")
    check('Firebase really is blocked in tests', blocked == 'blocked', blocked)
    check('no JS errors anywhere in the run', not errs, errs)
    pg.close()


def main():
    random.seed(7)
    site = make_site()
    httpd, url = serve(site)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
            try:
                run(browser, url)
            except Exception:
                traceback.print_exc(); check('test run finished without crashing', False)
            browser.close()
    finally:
        httpd.shutdown(); shutil.rmtree(site, ignore_errors=True)
    bad = [r for r in results if not r[1]]
    print('\n%d passed, %d failed' % (len(results) - len(bad), len(bad)))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
