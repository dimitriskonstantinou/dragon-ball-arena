"""
Real-browser end-to-end tests (Playwright, headless Chromium).

Starts the actual server (python app.py) on a free port with a throwaway
SQLite database, then drives two separate browser profiles through the real
interface (web/, served at /) exactly like two players would: register, pick a team, matchmake, play
turns (queue skills, aim at targets, pay Ki in the payment dialog) until one
side wins. Also covers sessions, reloads, network loss and the disconnect/forfeit lifecycle.
Any JavaScript error in either browser fails the test. Needs a built interface (python ../tools/check_web.py).

Run with:  python test_browser_e2e.py
Needs:     pip install -r requirements-dev.txt && python -m playwright install chromium
Never touches backend/game.db.
"""
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

# Battle-log text has signs like '−' that a Windows console can't print: never let the report itself crash.
sys.stdout.reconfigure(errors='backslashreplace')
BACKEND = os.path.dirname(os.path.abspath(__file__))
MAX_TURNS = 80
FAILURES = []
OPEN_PAGES = []  # (label, page) -- dumped as screenshots + battle logs when a test crashes

# Browser console messages that are expected, with the reason. They are counted
# and printed, never silently dropped. Anything else fails the test.
KNOWN_CONSOLE_NOISE = {
    'status of 401': "GET /api/me answers 401 when logged out -- that's how the interface detects it (audit FE note)",
    'Invalid frame header': "dev server (Werkzeug) closing a WebSocket on page reload/logout; prod uses gunicorn+gevent",
}


def check(name, condition, detail=""):
    if condition:
        print(f"  PASS: {name}")
    else:
        FAILURES.append(name)
        print(f"  FAIL: {name}  {detail}")


# --- server -------------------------------------------------------------------

def start_server(tmp, name='server', **extra_env):
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    # ~14 test accounts are registered from 127.0.0.1; the per-IP limit itself is covered by the smoke test.
    env = dict(os.environ, PORT=str(port), REGISTER_LIMIT='100000', **extra_env,
               DATABASE_URL='sqlite:///' + os.path.join(tmp, f'{name}.db').replace('\\', '/'))
    log = open(os.path.join(tmp, f'{name}.log'), 'w', encoding='utf-8')
    proc = subprocess.Popen([sys.executable, 'app.py'], cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL)
    url = f'http://127.0.0.1:{port}'
    for _ in range(100):
        try:
            urllib.request.urlopen(url + '/healthz', timeout=1)
            return proc, url, log
        except OSError:
            if proc.poll() is not None:
                break
            time.sleep(0.1)
    proc.kill()
    log.close()
    raise RuntimeError("server didn't start; see " + os.path.join(tmp, f'{name}.log'))


def real_errors(errors):
    """Splits collected messages into unexpected ones and counted known noise.
    WebSocket teardown noise only counts as known if a navigation (reload/logout)
    happened in that browser -- during uninterrupted play it is a real error."""
    unexpected, noise, navigated = [], {}, set()
    for e in errors:
        label = e.split(' ', 1)[0]
        if e.endswith('--- navigated ---'):
            navigated.add(label)
            continue
        key = next((k for k in KNOWN_CONSOLE_NOISE if k in e), None)
        if key and (key != 'Invalid frame header' or label in navigated):
            noise[key] = noise.get(key, 0) + 1
        else:
            unexpected.append(e)
    for key, n in noise.items():
        print(f"    (known console noise x{n}: {KNOWN_CONSOLE_NOISE[key]})")
    return unexpected


class LateGoodbyeProxy:
    """A network like Render's (BE-15): when the browser closes its websocket, the server only hears about
    it `hold` seconds later. (What a page still sends on the open websocket arrives normally: like on Render,
    the goodbye of a closed tab gets through; a reloading page sends none.)"""

    def __init__(self, url, hold):
        target = urlparse(url)
        self.target, self.hold = (target.hostname, target.port), hold
        self.listener = socket.create_server(('127.0.0.1', 0))
        self.url = f'http://127.0.0.1:{self.listener.getsockname()[1]}'
        self.browser_sides = []
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                client, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    def _serve(self, client):
        self.browser_sides.append(client)
        server = socket.create_connection(self.target)
        threading.Thread(target=self._to_browser, args=(server, client), daemon=True).start()
        held = False
        try:
            data = client.recv(65536)
            if b'upgrade: websocket' in data.lower():
                server.sendall(data)
                held = True
                self._frames_to_server(client, server)
            else:
                while data:
                    server.sendall(data)
                    data = client.recv(65536)
        except OSError:
            pass
        if held:
            try:
                client.shutdown(socket.SHUT_RDWR)    # the browser gets its answer at once; only the server waits
            except OSError:
                pass
            time.sleep(self.hold)
        server.close()

    @staticmethod
    def _to_browser(server, client):
        try:
            while data := server.recv(65536):
                client.sendall(data)
        except OSError:
            pass
        client.close()

    @staticmethod
    def _frames_to_server(client, server):
        buf = b''
        while True:
            while True:                              # one whole frame (client frames are always masked)
                if len(buf) >= 2:
                    size, head = buf[1] & 127, 2
                    if size >= 126:
                        extra = 2 if size == 126 else 8
                        size, head = int.from_bytes(buf[2:2 + extra], 'big'), 2 + extra
                    total = head + 4 + size
                    if len(buf) >= total:
                        break
                chunk = client.recv(65536)
                if not chunk:
                    return
                buf += chunk
            frame, buf = buf[:total], buf[total:]
            if frame[0] & 15 == 8:                   # the close frame
                return
            server.sendall(frame)

    def cut(self):
        """A network loss: every open connection of the browser breaks at once (the server hears it `hold` s later)."""
        for side in self.browser_sides:
            try:
                side.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self.browser_sides = []

    def close(self):
        self.listener.close()


# --- player actions (UI only) -------------------------------------------------

def open_page(browser, url, errors, label, path='/'):
    """A fresh browser profile on the interface. Errors, unexpected navigations and requests to other sites are
    collected in `errors`."""
    context = browser.new_context()
    page = context.new_page()
    page.set_default_timeout(10_000)
    page.on('pageerror', lambda e: errors.append(f'{label}: {e}'))
    page.on('console', lambda m: m.type == 'error' and errors.append(f'{label} console: {m.text}'))
    page.on('framenavigated', lambda f: f == page.main_frame and errors.append(f'{label} --- navigated ---'))
    own_host = urlparse(url).netloc
    page.on('request', lambda r: urlparse(r.url).netloc not in (own_host, '')
            and errors.append(f'{label} third-party request: {r.url}'))
    OPEN_PAGES.append((label, page))
    page.goto(url + path)
    return context, page


def register(page, label):
    """Registers through the new form, pressing Enter (not clicking)."""
    page.wait_for_selector('form.auth-form')
    page.get_by_role('link', name='Create one').click()
    name = f'{label}_{uuid.uuid4().hex[:6]}'
    page.get_by_label('Username').fill(name)
    page.get_by_label('Email').fill(f'{name}@e2e.local')
    page.get_by_label('Password').fill('e2e-password')
    page.get_by_label('Password').press('Enter')
    page.wait_for_selector('.lobby')
    page.wait_for_function("document.querySelectorAll('.roster .card').length >= 3")
    page.wait_for_selector('.dot.online')
    return name


def slot_names(page):
    return [t.strip() for t in page.locator('.slots .slot.filled span').all_inner_texts()]


def test_login_and_lobby(browser, url):
    """Steps 47 + 49: login + lobby: forms, session, team slots, skills, remembered team, cancel."""
    errors = []
    ctx, page = open_page(browser, url, errors, 'nu', path='/next/lobby')
    page.wait_for_selector('form.auth-form')
    check("an old /next/ address leads to the interface at /; without a login it opens the login form",
          page.locator('form.auth-form h2').inner_text() == 'Log in' and page.url == url + '/login', page.url)
    name = register(page, 'nu')
    check("registering with Enter lands in the lobby, showing the player", name in page.locator('.topbar .who').inner_text())
    page.get_by_role('button', name='Log out').click()
    page.wait_for_selector('form.auth-form')
    page.get_by_label('Username').fill(name)
    page.get_by_label('Password').fill('wrong-password')
    page.get_by_label('Password').press('Enter')
    page.wait_for_function("document.querySelector('.form-error').innerText.length > 0")
    check("a wrong password shows the server's message on the form", 'invalid username or password' in
          page.locator('.form-error').inner_text(), page.locator('.form-error').inner_text())
    page.get_by_label('Password').fill('e2e-password')
    page.get_by_label('Password').press('Enter')
    page.wait_for_selector('.lobby')
    check("...and the right one logs in", name in page.locator('.topbar .who').inner_text())

    find = page.locator('button.find')
    check("Find is disabled until 3 characters are picked", find.is_disabled() and 'Pick 3 more' in find.inner_text())
    cards = page.locator('.roster .card')
    for i in (0, 1, 2):
        cards.nth(i).click()
    picked = slot_names(page)
    check("clicking 3 characters fills the 3 team slots in order",
          picked == [cards.nth(i).locator('span').inner_text().strip() for i in (0, 1, 2)], picked)
    check("...and shows the last one's skills (name, cost, description)",
          page.locator('.details h2').inner_text() == picked[2] and page.locator('.details .skill').count() >= 4
          and page.locator('.details .ki-cost').count() >= 4)
    cards.nth(3).click()
    check("a 4th character doesn't fit, but its skills are shown", slot_names(page) == picked
          and page.locator('.details h2').inner_text() == cards.nth(3).locator('span').inner_text().strip())
    page.locator('.slots .slot.filled').nth(1).click()
    check("clicking a slot takes that character out", slot_names(page) == [picked[0], picked[2]], slot_names(page))
    cards.nth(1).click()
    kept = slot_names(page)
    page.reload()
    page.wait_for_selector('.lobby')
    page.wait_for_function("document.querySelectorAll('.slots .slot.filled').length === 3")
    check("the login survives a reload, and so does the team", name in page.locator('.topbar .who').inner_text()
          and slot_names(page) == kept, (slot_names(page), kept))

    page.locator('button.find').click()
    page.wait_for_selector('.searching')
    page.wait_for_timeout(1200)
    check("searching shows a running clock and a Cancel button", '0:01' in page.locator('.searching').inner_text()
          or '0:02' in page.locator('.searching').inner_text(), page.locator('.searching').inner_text())
    check("...and the team can't change meanwhile", page.locator('.slots .slot.filled').first.is_disabled())
    page.get_by_role('button', name='Cancel').click()
    page.wait_for_selector('button.find')
    check("Cancel stops the search", not page.locator('.searching').is_visible())
    other_ctx, other = open_page(browser, url, errors, 'xi')
    register(other, 'xi')
    for i in (0, 1, 2):
        other.locator('.roster .card').nth(i).click()
    other.locator('button.find').click()
    other.wait_for_selector('.searching')
    other.wait_for_timeout(1500)
    check("...on the server too: the next searcher isn't matched with them",
          other.locator('.searching').is_visible() and other.url.endswith('/lobby'), other.url)
    other.get_by_role('button', name='Cancel').click()
    other_ctx.close()

    page.set_viewport_size({'width': 375, 'height': 812})
    check("on a phone-sized screen nothing is wider than the screen",
          page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
    unexpected = real_errors(errors)
    check("no JavaScript errors and nothing loaded from another site", unexpected == [], unexpected)
    ctx.close()


def battle_pair(browser, url, errors, labels, picks=((0, 1, 2), (0, 1, 2)), first_url=None):
    """Two players, registered, matched, both on the battle screen."""
    pages = []
    for k, label in enumerate(labels):
        ctx, page = open_page(browser, (first_url if k == 0 and first_url else url), errors, label)
        register(page, label)
        for i in picks[k]:
            page.locator('.roster .card').nth(i).click()
        pages.append((ctx, page))
    for _, page in pages:
        page.locator('button.find').click()
    for _, page in pages:
        page.wait_for_url('**/battle', timeout=15_000)
        page.wait_for_function("document.querySelectorAll('.my-team .fighter').length === 3 && "
                               "document.querySelectorAll('.enemy-team .fighter').length === 3")
    return pages


def nb_status(page):
    return (page.get_by_test_id('status-line').text_content() or '').strip()


def nb_my_turn(page):
    return nb_status(page) == 'Your turn'


def nb_over(page):
    return page.get_by_test_id('end-screen').count() > 0


def nb_take_turn(page, attack=True):
    """Queues one skill per character like a player (damage first), targets with a click, pays, ends the turn."""
    for k in range(3):
        if nb_over(page) or not nb_my_turn(page):
            return
        fighter = page.locator('.my-team .fighter').nth(k)
        if fighter.locator('.queued').count() or not attack:
            continue
        buttons = fighter.locator('.skill-button:not([disabled])')
        if buttons.count() == 0:
            continue
        damage = fighter.locator('.skill-button:not([disabled])', has_text='Dmg')
        (damage.first if damage.count() else buttons.first).click()
        target = page.locator('button.target')
        if target.count():
            target.first.click()
        page.wait_for_timeout(150)
    if nb_over(page) or not nb_my_turn(page):
        return
    before = page.get_by_test_id('status-line').text_content()
    page.get_by_test_id('end-turn').click()
    pay = page.locator('dialog.pay[open]')
    try:
        pay.wait_for(timeout=1_000)
        need = int(page.locator('dialog.pay p').nth(1).inner_text().split('(')[1].split('/')[1].split(')')[0])
        for d in range(need):
            pay.locator('.die-choice:not(.picked)').first.click()
        pay.get_by_role('button', name='Pay and end turn').click()
    except Exception:
        pass   # no "any type" costs: the turn was committed directly
    page.wait_for_function("(b) => document.querySelector('[data-testid=status-line]').textContent !== b || "
                           "!!document.querySelector('[data-testid=end-screen]')", arg=before, timeout=10_000)


def test_full_match(browser, url):
    """Step 48: a whole match through the battle screen, then the end screen and back to the lobby."""
    errors = []
    pages = battle_pair(browser, url, errors, ('rho', 'sigma'))
    a, b = pages[0][1], pages[1][1]
    check("both players see 3 vs 3, whose turn it is, and the countdown",
          {nb_status(a), nb_status(b)} == {'Your turn', "Opponent's turn"} and 'turn ends in' in a.get_by_test_id('timer').inner_text())
    first = a if nb_my_turn(a) else b
    check("on the first turn the player can see why a skill is unavailable (not only on hover)",
          first.locator('.my-team .reason').count() > 0, first.locator('.my-team .reason').count())
    turns, seen = 0, None
    while not (nb_over(a) and nb_over(b)) and turns < MAX_TURNS:
        active = a if nb_my_turn(a) else b
        nb_take_turn(active)
        turns += 1
        watcher = b if active is a else a
        if seen is None and watcher.locator('.float.damage').count():
            seen = (watcher.locator('.log .battle.by-enemy').all_inner_texts(), watcher.locator('.float.damage').first.text_content())
    # Step 50 (FE-1): the opponent sees what happened, in words and as a number over the portrait.
    check("the opponent's log says who used what on whom and what it did (e.g. 'Enemy X used Y on your Z: your Z −20')",
          seen is not None and any(t.startswith('Enemy ') and ' used ' in t and '−' in t for t in seen[0]), seen)
    check("...and the damage floats over the hit portrait", seen is not None and seen[1].startswith('−'), seen)
    print('    (opponent saw: ' + ' | '.join((seen or [[]])[0][:3]) + ')')
    check(f"a full match is played through the new interface ({turns} turns)", nb_over(a) and nb_over(b), (nb_status(a), nb_status(b)))
    winner, loser = (a, b) if 'Victory' in a.get_by_test_id('end-screen').inner_text() else (b, a)
    check("...one sees Victory, the other Defeat", 'Defeat' in loser.get_by_test_id('end-screen').inner_text())
    check("...and the final hit is on the board: every enemy of the winner is down (FE-2)",
          winner.locator('.enemy-team .fighter.down').count() == 3, winner.locator('.enemy-team .fighter.down').count())
    winner.get_by_role('button', name='Back to lobby').click()
    winner.wait_for_selector('.lobby')
    # The lobby shows the stats it had; the saved result follows a moment later (the page asks the server again).
    counted = lambda page, text: page.wait_for_function(
        "t => document.querySelector('.topbar .who').textContent.includes(t)", arg=text, timeout=5_000) and True
    check("Back to lobby works and the win is counted", counted(winner, '1W'), winner.locator('.topbar .who').inner_text())
    loser.get_by_role('button', name='Play again').click()
    loser.wait_for_selector('.searching')
    check("Play again searches at once with the same team, and the loss is counted", counted(loser, '1L'),
          loser.locator('.topbar .who').inner_text())
    loser.get_by_role('button', name='Cancel').click()
    unexpected = real_errors(errors)
    check("no JavaScript errors and nothing loaded from another site", unexpected == [], unexpected)
    for ctx, _ in pages:
        ctx.close()


def test_targets_reload_drop_surrender(browser, url):
    """Step 48: untargetable enemies (ENG-4), reload and network drop behind a Render-like network (BE-2, BE-15),
    surrender behind a confirmation (BE-4)."""
    errors = []
    proxy = LateGoodbyeProxy(url, hold=6)
    pages = battle_pair(browser, url, errors, ('tau', 'upsilon'), first_url=proxy.url)
    a, b = pages[0][1], pages[1][1]
    a.wait_for_function("socket => true")
    if not nb_my_turn(a):
        nb_take_turn(b, attack=False)
        a.wait_for_function("document.querySelector('[data-testid=status-line]').textContent === 'Your turn'")
    def wait_turn(page):
        page.wait_for_function("document.querySelector('[data-testid=status-line]').textContent === 'Your turn'")

    def try_to_aim():
        """Clicks a's skills until one aims at the enemies; skills queued at once are undone. True if aiming."""
        for k in range(3):
            fighter = a.locator('.my-team .fighter').nth(k)
            n = 0
            while n < fighter.locator('.skill-button:not([disabled])').count():
                fighter.locator('.skill-button:not([disabled])').nth(n).click()
                n += 1
                # Either aiming starts at once, or (a skill without aiming) it shows as queued once the server answered.
                a.wait_for_function(f"!!document.querySelector('button.target') || "
                                    f"!!document.querySelectorAll('.my-team .fighter')[{k}].querySelector('.queued')",
                                    timeout=5_000)
                if a.locator('.enemy-team button.target').count():
                    return True
                a.keyboard.press('Escape')
                if fighter.locator('.queued').count():          # a skill without aiming was queued at once: undo it
                    fighter.locator('.queued button').click()
                    fighter.locator('.skill-list').wait_for()
        return False

    # The dice are random: with too few (or the wrong) Ki, a has nothing that aims at an enemy. So both first pass a few
    # rounds to collect Ki, and if a still can't aim, it is tried again with b's next character's Afterimage.
    for _ in range(2):
        nb_take_turn(a, attack=False)
        wait_turn(b)
        nb_take_turn(b, attack=False)
        wait_turn(a)
    aimed, shielded = False, 0
    for shielded in range(3):
        nb_take_turn(a, attack=False)
        wait_turn(b)
        b.locator('.my-team .fighter').nth(shielded).locator('.skill-button').last.click()   # its Afterimage (self)
        b.locator('.my-team .fighter').nth(shielded).locator('.queued').wait_for()
        nb_take_turn(b, attack=False)
        wait_turn(a)
        if shielded == 0:
            check("the enemy now shows as invulnerable", 'Invulnerable' in a.locator('.enemy-team .fighter').first.inner_text())
            check("going from the lobby to the battle kept each page's one game connection (nobody 'left' or 'reconnected')",
                  'RECONNECTED' not in a.locator('.log').inner_text() + b.locator('.log').inner_text())
        aimed = try_to_aim()
        if aimed:
            break
    enemies = a.locator('.enemy-team .fighter')
    check(f"aiming at the enemies: the invulnerable one can't be picked, the others can (try {shielded + 1} of 3)",
          aimed and enemies.nth(shielded).locator('.untargetable').count() == 1
          and a.locator('.enemy-team button.target').count() >= 1, (aimed, shielded))
    a.keyboard.press('Escape')
    check("Esc cancels aiming", a.locator('button.target').count() == 0)

    started = time.time()
    a.reload()
    a.wait_for_selector('[data-testid=battle]', timeout=5_000)
    a.wait_for_function("document.querySelectorAll('.my-team .fighter').length === 3")
    check("after a reload the player is back on the battle screen before the old goodbye arrives",
          time.time() - started < proxy.hold and a.url.endswith('/battle'), time.time() - started)
    proxy.cut()
    a.wait_for_timeout(3000)                            # the page reconnects by itself
    active = a if nb_my_turn(a) else b
    before = nb_status(a)
    nb_take_turn(active, attack=False)
    check("after a network loss it reconnects and plays on (a turn goes through)", nb_status(a) != before, before)
    a.wait_for_timeout(proxy.hold * 1000)
    # Like on Render: the old connection's goodbye arrives late. The opponent may be told the player left only
    # together with their return (Step 48 live run: a network loss shows as DISCONNECTED + RECONNECTED).
    told = b.locator('.log').inner_text()
    check("the opponent isn't left thinking the player is gone (told nothing, or told they're back)",
          'disconnected' not in b.locator('.battle-top').inner_text()
          and ('DISCONNECTED' not in told or 'RECONNECTED' in told), told[-300:])

    a.get_by_role('button', name='Surrender').click()
    a.get_by_role('button', name='Keep playing').click()
    check("Keep playing keeps the match going", not nb_over(a))
    a.get_by_role('button', name='Surrender').click()
    a.locator('dialog.confirm').get_by_role('button', name='Surrender').click()
    a.wait_for_selector('[data-testid=end-screen]')
    b.wait_for_selector('[data-testid=end-screen]')
    check("surrendering ends the match for both, as a loss for the one who gave up",
          'Defeat' in a.get_by_test_id('end-screen').inner_text() and 'Victory' in b.get_by_test_id('end-screen').inner_text()
          and 'SURRENDERED' in b.locator('.log').inner_text())
    unexpected = real_errors(errors)
    check("no JavaScript errors", unexpected == [], unexpected)
    for ctx, _ in pages:
        ctx.close()
    proxy.close()


def test_idle_player_times_out_and_forfeits(browser, url):
    """Runs against a server with a 2-second turn limit: nobody acts, so turns pass on their own (the real
    background ticker) until a player has timed out 3 times in a row and forfeits."""
    errors = []
    pages = battle_pair(browser, url, errors, ('zeta', 'eta'))
    a, b = pages[0][1], pages[1][1]
    check("the countdown is shown", 'turn ends in' in a.get_by_test_id('timer').inner_text())
    for page in (a, b):
        page.get_by_test_id('end-screen').wait_for(timeout=45_000)
    ends = a.get_by_test_id('end-screen').inner_text() + b.get_by_test_id('end-screen').inner_text()
    check("with nobody acting, turns pass on their own until someone forfeits", 'Victory' in ends and 'Defeat' in ends, ends)
    logs = a.locator('.log').inner_text() + b.locator('.log').inner_text()
    check("players are told each time a turn ran out", 'ran out of time' in logs)
    check("...and that the match ended by forfeit", 'FORFEITS' in logs)
    check("the countdown disappears when the match is over",
          a.get_by_test_id('timer').count() == 0 and b.get_by_test_id('timer').count() == 0)
    unexpected = real_errors(errors)
    check("no JavaScript errors", unexpected == [], unexpected)
    for ctx, _ in pages:
        ctx.close()


def test_disconnect_forfeits_to_opponent(browser, url):
    """A server with RECONNECT_SECONDS=3, behind a network that reports closed connections late (like Render):
    closing the tab is noticed at once (the page says goodbye), and the one who doesn't come back loses."""
    errors = []
    proxy = LateGoodbyeProxy(url, hold=8)
    pages = battle_pair(browser, url, errors, ('delta', 'epsilon'), first_url=proxy.url)
    a, b = pages[0][1], pages[1][1]
    closed = time.time()
    a.close()                                       # player a closes the tab mid-match and never comes back
    b.wait_for_function("document.querySelector('.battle-top').textContent.includes('(disconnected)')", timeout=6_000)
    check("closing the tab is noticed at once (the page says goodbye), not when the network reports it",
          time.time() - closed < proxy.hold - 2, time.time() - closed)
    check("...the remaining player is told the opponent left and has time to come back",
          'DISCONNECTED -- waiting' in b.locator('.log').inner_text() and not nb_over(b))
    b.get_by_test_id('end-screen').wait_for(timeout=20_000)
    check("...and once the grace period runs out, the remaining player wins",
          'Victory' in b.get_by_test_id('end-screen').inner_text())
    check("...and is told why", "DIDN'T COME BACK IN TIME" in b.locator('.log').inner_text())
    check("no JavaScript errors in the remaining player's browser",
          real_errors([e for e in errors if e.startswith('epsilon')]) == [], errors)
    for ctx, _ in pages:
        ctx.close()
    proxy.close()


TESTS = [test_login_and_lobby, test_full_match, test_targets_reload_drop_surrender]
# Run on a second server with short limits (TURN_SECONDS=2, RECONNECT_SECONDS=3) so they finish quickly.
FAST_TIMER_TESTS = [test_idle_player_times_out_and_forfeits, test_disconnect_forfeits_to_opponent]

if __name__ == '__main__':
    tmp = tempfile.mkdtemp(prefix='dba_e2e_')
    # Normally the tests start their own dev servers. E2E_URL / E2E_FAST_URL point them at servers that
    # are already running instead -- e.g. the production Docker image (the fast one must have
    # TURN_SECONDS=2 RECONNECT_SECONDS=3 and both REGISTER_LIMIT raised, as start_server does).
    servers = []
    url, fast_url = os.environ.get('E2E_URL'), os.environ.get('E2E_FAST_URL')
    if not url:
        proc, url, log = start_server(tmp)
        servers.append((proc, log))
    if not fast_url:
        fast_proc, fast_url, fast_log = start_server(tmp, name='fast_timer_server', TURN_SECONDS='2',
                                                     RECONNECT_SECONDS='3')
        servers.append((fast_proc, fast_log))
    print(f"servers: {url} and {fast_url} ({'external' if not servers else 'started here'})")
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            for t, t_url in [(t, url) for t in TESTS] + [(t, fast_url) for t in FAST_TIMER_TESTS]:
                print(f"{t.__name__}:")
                try:
                    t(browser, t_url)
                except Exception as e:
                    FAILURES.append(t.__name__)
                    print(f"  FAIL: {t.__name__} raised {type(e).__name__}: {str(e).splitlines()[0]}")
                    for label, page in OPEN_PAGES:
                        if page.is_closed():
                            continue
                        shot = os.path.join(tmp, f'{t.__name__}_{label}.png')
                        page.screenshot(path=shot, full_page=True)
                        seen = page.evaluate("""() => [...['.log', '[data-testid=status-line]', '.instruction']]
                            .map(q => (document.querySelector(q) || {}).textContent || '')""")
                        log_text = ' | '.join(seen[0][-600:].splitlines())
                        print(f"    {label}: url={page.url} status={seen[1]!r} instruction={seen[2]!r} screenshot={shot}")
                        print(f"    {label} log: {log_text}")
                OPEN_PAGES.clear()
            browser.close()
    finally:
        for server, server_log in servers:
            server.terminate()
            server.wait(timeout=10)
            server_log.close()
    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S): {FAILURES}\nServer log: {os.path.join(tmp, 'server.log')}")
        raise SystemExit(1)
    print(f"All {len(TESTS) + len(FAST_TIMER_TESTS)} browser test functions passed.")
