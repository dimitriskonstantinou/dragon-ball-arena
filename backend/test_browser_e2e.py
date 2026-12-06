"""
Real-browser end-to-end tests (Playwright, headless Chromium).

Starts the actual server (python app.py) on a free port with a throwaway
SQLite database, then drives two separate browser profiles through the real
UI exactly like two players would: register, pick a team, matchmake, play
turns (queue skills, pick targets, pay Ki in the payment dialog) until one
side wins. Also covers sessions and the disconnect/forfeit lifecycle.
Any JavaScript error in either browser fails the test.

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

BACKEND = os.path.dirname(os.path.abspath(__file__))
MAX_TURNS = 80
FAILURES = []
OPEN_PAGES = []  # (label, page) -- dumped as screenshots + battle logs when a test crashes
SURRENDER_ANSWERS = {}  # label -> True/False: how that player answers the "Surrender?" confirm

# Browser console messages that are expected, with the reason. They are counted
# and printed, never silently dropped. Anything else fails the test.
KNOWN_CONSOLE_NOISE = {
    'status of 401': "GET /api/me answers 401 when logged out -- that's how the frontend detects it (audit FE note)",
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
            urllib.request.urlopen(url + '/', timeout=1)
            return proc, url, log
        except OSError:
            if proc.poll() is not None:
                break
            time.sleep(0.1)
    proc.kill()
    log.close()
    raise RuntimeError("server didn't start; see " + os.path.join(tmp, f'{name}.log'))


# --- player actions (UI only) -------------------------------------------------

def new_player(browser, url, errors, label):
    context = browser.new_context()
    page = context.new_page()
    page.set_default_timeout(10_000)
    page.on('pageerror', lambda e: errors.append(f'{label}: {e}'))
    page.on('console', lambda m: m.type == 'error' and errors.append(f'{label} console: {m.text}'))
    page.on('framenavigated', lambda f: f == page.main_frame and errors.append(f'{label} --- navigated ---'))
    page.on('dialog', lambda d: answer_dialog(d, label, errors))
    # Everything must come from our own server (no third-party scripts; Step 21).
    own_host = urlparse(url).netloc
    page.on('request', lambda r: urlparse(r.url).netloc not in (own_host, '')
            and errors.append(f'{label} third-party request: {r.url}'))
    OPEN_PAGES.append((label, page))
    page.goto(url)
    name = f'{label}_{uuid.uuid4().hex[:6]}'
    # First load fetches socket.io from a CDN (audit SEC-8) and then checks the session -- wait for the form.
    page.wait_for_selector('#login-form a', state='visible', timeout=30_000)
    page.click('#login-form a')
    page.fill('#register-username', name)
    page.fill('#register-email', f'{name}@e2e.local')
    page.fill('#register-password', 'e2e-password')
    page.click('#register-form .big-btn')
    page.wait_for_selector('#lobby-screen', state='visible')
    page.wait_for_function("document.querySelectorAll('#char-grid .select-card').length >= 3")
    return context, page, name


def answer_dialog(dialog, label, errors):
    """The surrender confirm is expected and answered as the test says; any
    other dialog (e.g. a stray alert) is unexpected and fails the test."""
    if dialog.type == 'confirm' and dialog.message.startswith('Surrender') and label in SURRENDER_ANSWERS:
        dialog.accept() if SURRENDER_ANSWERS[label] else dialog.dismiss()
        return
    errors.append(f'{label} dialog: {dialog.message}')
    dialog.dismiss()


def find_match(page, card_indexes):
    cards = page.locator('#char-grid .select-card')
    for i in card_indexes:
        cards.nth(i).click()
    page.click('#find-match-btn')


def status(page):
    return page.locator('#status').inner_text()


def game_over(page):
    return status(page) in ('YOU WIN!', 'YOU LOSE!')


def is_my_turn(page):
    return page.locator('#end-turn').is_visible()


def queue_skills(page):
    """For each of my characters, queue its first usable skill (damage first)."""
    queued = 0
    for i in range(page.locator('#my-team .char-card').count()):
        if game_over(page):  # a counter-trap can end the match mid-queue
            break
        card = page.locator('#my-team .char-card').nth(i)
        buttons = card.locator('.skill-btn:not([disabled])')
        if buttons.count() == 0:
            continue
        texts = [buttons.nth(j).inner_text() for j in range(buttons.count())]
        order = sorted(range(len(texts)), key=lambda j: 'Dmg' not in texts[j])
        buttons.nth(order[0]).click()
        instruction = page.locator('#instruction').inner_text()
        # Click the portrait like a player would: the middle of your own card is
        # covered by skill buttons, which would select another skill instead.
        if 'ENEMY' in instruction:
            # Like a player: never click a greyed-out (invulnerable = untargetable) enemy.
            targets = page.locator('#enemy-team .char-card:not(.dead):not(.untargetable) .char-img')
            if targets.count() == 0:
                continue
            target = targets.first
        else:  # ally / self skills: this same character
            target = page.locator('#my-team .char-card').nth(i).locator('.char-img')
        log_lines = page.locator('#log div').count()
        # Status badges sit over the top-right of the portrait (UI_PLAN #8), so
        # aim at the lower-left corner, the part a player can still click.
        target.click(position={'x': 12, 'y': 100})
        # The server answers with either a new state (cancel button appears) or an error line.
        page.wait_for_function(
            f"document.querySelectorAll('#my-team .char-card')[{i}].querySelector('.cancel-btn')"
            f" || document.querySelectorAll('#log div').length > {log_lines}")
        queued += page.locator('#my-team .char-card').nth(i).locator('.cancel-btn').count()
    return queued


def end_turn(page):
    page.click('#end-turn')
    if page.locator('#payment-modal[open]').count():
        while page.locator('#confirm-payment-btn').is_disabled():
            page.locator('#available-payment-dice .die').first.click()
        page.click('#confirm-payment-btn')


def wait_for_turn_change(pages, previous):
    deadline = time.time() + 10
    while time.time() < deadline:
        if any(game_over(p) for p in pages):
            return
        if not is_my_turn(previous):
            return
        time.sleep(0.05)
    raise TimeoutError("turn did not pass")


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


# --- tests ----------------------------------------------------------------------

def test_full_match(browser, url):
    errors = []
    ctx1, p1, name1 = new_player(browser, url, errors, 'alpha')
    ctx2, p2, name2 = new_player(browser, url, errors, 'beta')
    check("two players register through the UI and reach the lobby", True)

    find_match(p1, [0, 1, 2])
    find_match(p2, [2, 3, 4])
    p1.wait_for_selector('#game-screen', state='visible')
    p2.wait_for_selector('#game-screen', state='visible')
    pages = [p1, p2]
    p1.wait_for_function("document.querySelectorAll('#my-team .char-card').length === 3")
    p2.wait_for_function("document.querySelectorAll('#my-team .char-card').length === 3")
    check("matchmaking pairs them and both see the battle board",
          p1.locator('#enemy-team .char-card').count() == 3 and p2.locator('#enemy-team .char-card').count() == 3)
    check("exactly one player has the turn", is_my_turn(p1) != is_my_turn(p2))
    check("both players see the turn countdown",
          all('turn ends in' in p.locator('#turn-timer').inner_text() for p in pages),
          [p.locator('#turn-timer').inner_text() for p in pages])

    turns, moves = 0, 0
    while turns < MAX_TURNS and not any(game_over(p) for p in pages):
        active = p1 if is_my_turn(p1) else p2
        moves += queue_skills(active)
        if any(game_over(p) for p in pages):
            break  # e.g. a hidden counter-trap killed the last character while queueing
        end_turn(active)
        wait_for_turn_change(pages, active)
        turns += 1

    print(f"    (match lasted {turns} turns, {moves} skills queued)")
    check(f"the match is played to a finish within {MAX_TURNS} turns", any(game_over(p) for p in pages),
          f"after {turns} turns")
    for p in pages:
        p.wait_for_function("['YOU WIN!', 'YOU LOSE!'].includes(document.getElementById('status').innerText)")
    results = {status(p1), status(p2)}
    check("one player sees YOU WIN! and the other YOU LOSE!", results == {'YOU WIN!', 'YOU LOSE!'}, results)
    check("skills were actually used during the match", moves > 0, moves)

    winner, loser = (p1, p2) if status(p1) == 'YOU WIN!' else (p2, p1)
    winner.wait_for_function("document.getElementById('user-badge-text').innerText.includes('W:1')")
    loser.wait_for_function("document.getElementById('user-badge-text').innerText.includes('L:1')")
    check("the result is saved and shown in both players' stats badge (W:1 / L:1)", True)
    unexpected = real_errors(errors)
    check("no JavaScript errors or alerts in either browser", unexpected == [], unexpected)
    ctx1.close()
    ctx2.close()


def test_session_survives_reload_and_logout_works(browser, url):
    errors = []
    ctx, page, name = new_player(browser, url, errors, 'gamma')
    page.reload()
    page.wait_for_selector('#lobby-screen', state='visible')
    check("the login session survives a page reload", name in page.locator('#user-badge-text').inner_text())
    page.click('#topbar a')
    page.wait_for_selector('#auth-screen', state='visible')
    check("logging out returns to the login screen", page.locator('#login-form').is_visible())
    unexpected = real_errors(errors)
    check("no JavaScript errors", unexpected == [], unexpected)
    ctx.close()


def test_disconnect_forfeits_to_opponent(browser, url):
    errors = []
    ctx1, p1, _ = new_player(browser, url, errors, 'delta')
    ctx2, p2, _ = new_player(browser, url, errors, 'epsilon')
    find_match(p1, [0, 1, 2])
    find_match(p2, [0, 1, 2])
    p1.wait_for_selector('#game-screen', state='visible')
    p2.wait_for_selector('#game-screen', state='visible')
    ctx2.close()  # player 2 closes the tab mid-match and never comes back
    p1.wait_for_function("document.getElementById('log').innerText.includes('DISCONNECTED -- waiting')")
    check("when the opponent disconnects, the remaining player is told they have time to come back",
          status(p1) != 'YOU WIN!')
    p1.wait_for_function("document.getElementById('status').innerText === 'YOU WIN!'", timeout=20_000)
    check("...and once the grace period runs out, the remaining player wins", True)
    check("...and is told why", "DIDN'T COME BACK IN TIME" in p1.locator('#log').inner_text())
    check("no JavaScript errors in the remaining player's browser",
          real_errors([e for e in errors if e.startswith('delta')]) == [], errors)
    ctx1.close()


def test_idle_player_times_out_and_forfeits(browser, url):
    """Runs against a server with a 2-second turn limit: nobody acts, so turns
    pass on their own (the real background ticker) until the player who never
    moves has timed out 3 times in a row and forfeits."""
    errors = []
    ctx1, p1, _ = new_player(browser, url, errors, 'zeta')
    ctx2, p2, _ = new_player(browser, url, errors, 'eta')
    find_match(p1, [0, 1, 2])
    find_match(p2, [0, 1, 2])
    p1.wait_for_selector('#game-screen', state='visible')
    p2.wait_for_selector('#game-screen', state='visible')
    p1.wait_for_function("document.getElementById('turn-timer').innerText.includes('turn ends in')")
    check("the countdown is shown", True)
    for p in (p1, p2):
        p.wait_for_function("['YOU WIN!', 'YOU LOSE!'].includes(document.getElementById('status').innerText)",
                            timeout=45_000)
    check("with nobody acting, turns pass on their own until someone forfeits",
          {status(p1), status(p2)} == {'YOU WIN!', 'YOU LOSE!'}, (status(p1), status(p2)))
    logs = p1.locator('#log').inner_text() + p2.locator('#log').inner_text()
    check("players are told each time a turn ran out", 'ran out of time' in logs)
    check("...and that the match ended by forfeit", 'FORFEITS' in logs)
    check("the countdown disappears when the match is over",
          p1.locator('#turn-timer').inner_text() == '' and p2.locator('#turn-timer').inner_text() == '')
    unexpected = real_errors(errors)
    check("no JavaScript errors", unexpected == [], unexpected)
    ctx1.close()
    ctx2.close()


def test_reload_mid_match_returns_to_the_match(browser, url):
    """BE-2: reloading the page used to forfeit the match on the spot."""
    errors = []
    ctx1, p1, _ = new_player(browser, url, errors, 'theta')
    ctx2, p2, _ = new_player(browser, url, errors, 'iota')
    find_match(p1, [0, 1, 2])
    find_match(p2, [2, 3, 4])
    for p in (p1, p2):
        p.wait_for_selector('#game-screen', state='visible')
        p.wait_for_function("document.querySelectorAll('#my-team .char-card').length === 3")
    my_names = p1.locator('#my-team .char-card').all_inner_texts()
    p1.reload()
    p1.wait_for_selector('#game-screen', state='visible')
    p1.wait_for_function("document.querySelectorAll('#my-team .char-card').length === 3")
    check("after a reload mid-match the player is back on the battle board",
          p1.locator('#lobby-screen').is_hidden() and status(p1) in ('PLAN YOUR MOVES', 'OPPONENT THINKING...'),
          status(p1))
    check("...with the same team", [t.split('\n')[0] for t in p1.locator('#my-team .char-card').all_inner_texts()]
          == [t.split('\n')[0] for t in my_names])
    # Depending on which arrives first (the old page's goodbye or the new page), the opponent either notices
    # nothing or is told about both -- never only that the player left.
    p2.wait_for_function("(t => t.includes('RECONNECTED') || !t.includes('DISCONNECTED'))"
                         "(document.getElementById('log').innerText)")
    check("...and the opponent isn't left thinking they're gone", True)
    active = p1 if is_my_turn(p1) else p2
    end_turn(active)
    wait_for_turn_change([p1, p2], active)
    check("...and the match carries on (a turn passes normally)", not is_my_turn(active) and not game_over(p1))
    unexpected = real_errors(errors)
    check("no JavaScript errors", unexpected == [], unexpected)
    ctx1.close()
    ctx2.close()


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


def test_reload_and_network_drop_when_goodbyes_arrive_late(browser, url):
    """BE-15: on Render the server hears about a closed connection 10 s late; a reload lost the match."""
    errors = []
    proxy = LateGoodbyeProxy(url, hold=6)
    ctx1, p1, _ = new_player(browser, proxy.url, errors, 'kappa')
    ctx2, p2, _ = new_player(browser, url, errors, 'lambda')
    p1.wait_for_function("socket.io.engine && socket.io.engine.transport.name === 'websocket'")
    find_match(p1, [0, 1, 2])
    find_match(p2, [2, 3, 4])
    for p in (p1, p2):
        p.wait_for_selector('#game-screen', state='visible')
        p.wait_for_function("document.querySelectorAll('#my-team .char-card').length === 3")

    def play_one_turn():
        if not is_my_turn(p1):
            end_turn(p2)
            p1.wait_for_selector('#end-turn', state='visible')
        end_turn(p1)
        p2.wait_for_selector('#end-turn', state='visible')
        p1.wait_for_selector('#end-turn', state='hidden')
        return not is_my_turn(p1)

    started = time.time()
    p1.reload()
    p1.wait_for_selector('#game-screen', state='visible', timeout=4_000)
    p1.wait_for_function("document.querySelectorAll('#my-team .char-card').length === 3")
    check("after a reload the player is back in the match before the old goodbye arrives",
          time.time() - started < proxy.hold, time.time() - started)
    check("...and can play", play_one_turn())
    p1.wait_for_function("socket.io.engine.transport.name === 'websocket'")
    p1.evaluate("window.reconnects = 0; socket.on('connect', () => window.reconnects++);"
                "socket.io.engine.transport.ws.close()")
    p1.wait_for_function("window.reconnects > 0 && socket.connected", timeout=8_000)
    p1.wait_for_timeout(300)
    check("after a short network drop the player can play on", play_one_turn())
    p1.wait_for_function("socket.io.engine.transport.name === 'websocket'")
    p1.wait_for_timeout(proxy.hold * 1000 + 500)     # all late goodbyes have arrived by now
    check("the late goodbyes change nothing: the opponent was never told the player left",
          'DISCONNECTED' not in p2.locator('#log').inner_text())
    check("...and both still play", play_one_turn() and not game_over(p1) and not game_over(p2))
    p1.close()                                       # really leaving still counts as leaving
    p2.wait_for_function("document.getElementById('log').innerText.includes('DISCONNECTED -- waiting')",
                         timeout=(proxy.hold - 2) * 1000)
    check("closing the tab is noticed at once (the page says goodbye), not when the network reports it", True)
    unexpected = real_errors(errors)
    check("no JavaScript errors", unexpected == [], unexpected)
    ctx1.close()
    ctx2.close()
    proxy.close()


def next_page(browser, url, errors, label):
    """A fresh browser profile on the NEW interface (/next/), watched like new_player's."""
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
    page.goto(url + '/next/')
    return context, page


def next_register(page, label):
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


def test_new_login_and_lobby(browser, url):
    """Step 47: login + lobby in the new interface (web/): forms, team slots, skills, remembered team, cancel."""
    errors = []
    ctx, page = next_page(browser, url, errors, 'nu')
    check("/next/ without a login opens the login form", page.locator('form.auth-form h2').inner_text() == 'Log in')
    name = next_register(page, 'nu')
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
    check("the team is remembered after a reload", slot_names(page) == kept, (slot_names(page), kept))

    page.locator('button.find').click()
    page.wait_for_selector('.searching')
    page.wait_for_timeout(1200)
    check("searching shows a running clock and a Cancel button", '0:01' in page.locator('.searching').inner_text()
          or '0:02' in page.locator('.searching').inner_text(), page.locator('.searching').inner_text())
    check("...and the team can't change meanwhile", page.locator('.slots .slot.filled').first.is_disabled())
    page.get_by_role('button', name='Cancel').click()
    page.wait_for_selector('button.find')
    check("Cancel stops the search", not page.locator('.searching').is_visible())
    other_ctx, other, _ = new_player(browser, url, errors, 'xi')        # searching in the current interface
    find_match(other, [0, 1, 2])
    other.wait_for_timeout(1500)
    check("...on the server too: the next searcher isn't matched with them", not other.locator('#game-screen').is_visible())
    other_ctx.close()

    page.set_viewport_size({'width': 375, 'height': 812})
    check("on a phone-sized screen nothing is wider than the screen",
          page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
    unexpected = real_errors(errors)
    check("no JavaScript errors and nothing loaded from another site", unexpected == [], unexpected)
    ctx.close()


def new_battle_pair(browser, url, errors, labels, picks=((0, 1, 2), (0, 1, 2)), first_url=None):
    """Two players on the NEW interface, registered, matched, both on the battle screen."""
    pages = []
    for k, label in enumerate(labels):
        ctx, page = next_page(browser, (first_url if k == 0 and first_url else url), errors, label)
        next_register(page, label)
        for i in picks[k]:
            page.locator('.roster .card').nth(i).click()
        pages.append((ctx, page))
    for _, page in pages:
        page.locator('button.find').click()
    for _, page in pages:
        page.wait_for_url('**/next/battle', timeout=15_000)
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


def test_new_battle_full_match(browser, url):
    """Step 48: a whole match through the new battle screen, then the end screen and back to the lobby."""
    errors = []
    pages = new_battle_pair(browser, url, errors, ('rho', 'sigma'))
    a, b = pages[0][1], pages[1][1]
    check("both players see 3 vs 3, whose turn it is, and the countdown",
          {nb_status(a), nb_status(b)} == {'Your turn', "Opponent's turn"} and 'turn ends in' in a.get_by_test_id('timer').inner_text())
    first = a if nb_my_turn(a) else b
    check("on the first turn the player can see why a skill is unavailable (not only on hover)",
          first.locator('.my-team .reason').count() > 0, first.locator('.my-team .reason').count())
    turns = 0
    while not (nb_over(a) and nb_over(b)) and turns < MAX_TURNS:
        active = a if nb_my_turn(a) else b
        nb_take_turn(active)
        turns += 1
    check(f"a full match is played through the new interface ({turns} turns)", nb_over(a) and nb_over(b), (nb_status(a), nb_status(b)))
    winner, loser = (a, b) if 'Victory' in a.get_by_test_id('end-screen').inner_text() else (b, a)
    check("...one sees Victory, the other Defeat", 'Defeat' in loser.get_by_test_id('end-screen').inner_text())
    check("...and the final hit is on the board: every enemy of the winner is down (FE-2)",
          winner.locator('.enemy-team .fighter.down').count() == 3, winner.locator('.enemy-team .fighter.down').count())
    winner.get_by_role('button', name='Back to lobby').click()
    winner.wait_for_selector('.lobby')
    check("Back to lobby works and the win is counted", ' 1W ' in winner.locator('.topbar .who').inner_text() + ' ',
          winner.locator('.topbar .who').inner_text())
    loser.get_by_role('button', name='Play again').click()
    loser.wait_for_selector('.searching')
    check("Play again searches at once with the same team", '1L' in loser.locator('.topbar .who').inner_text())
    loser.get_by_role('button', name='Cancel').click()
    unexpected = real_errors(errors)
    check("no JavaScript errors and nothing loaded from another site", unexpected == [], unexpected)
    for ctx, _ in pages:
        ctx.close()


def test_new_battle_targets_reload_drop_surrender(browser, url):
    """Step 48: untargetable enemies, reload and network drop behind a Render-like network, surrender."""
    errors = []
    proxy = LateGoodbyeProxy(url, hold=6)
    pages = new_battle_pair(browser, url, errors, ('tau', 'upsilon'), first_url=proxy.url)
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
          time.time() - started < proxy.hold and a.url.endswith('/next/battle'), time.time() - started)
    proxy.cut()
    a.wait_for_timeout(3000)                            # the page reconnects by itself
    active = a if nb_my_turn(a) else b
    before = nb_status(a)
    nb_take_turn(active, attack=False)
    check("after a network loss it reconnects and plays on (a turn goes through)", nb_status(a) != before, before)
    a.wait_for_timeout(proxy.hold * 1000)
    check("the opponent was never told the player left", 'disconnected' not in b.locator('.battle-top').inner_text())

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


def test_surrender_with_confirmation(browser, url):
    """BE-4: a Surrender button, behind a confirm dialog, ends the match as a loss."""
    errors = []
    ctx1, p1, _ = new_player(browser, url, errors, 'kappa')
    ctx2, p2, _ = new_player(browser, url, errors, 'lambda')
    find_match(p1, [0, 1, 2])
    find_match(p2, [2, 3, 4])
    for p in (p1, p2):
        p.wait_for_selector('#game-screen', state='visible')
        p.wait_for_function("document.querySelectorAll('#my-team .char-card').length === 3")
    check("both players see a Surrender button during the match",
          p1.locator('#surrender-btn').is_visible() and p2.locator('#surrender-btn').is_visible())

    SURRENDER_ANSWERS['kappa'] = False             # changes their mind
    p1.click('#surrender-btn')
    p1.wait_for_timeout(500)
    check("answering 'Cancel' keeps the match going", not game_over(p1) and not game_over(p2))

    SURRENDER_ANSWERS['kappa'] = True
    p1.click('#surrender-btn')
    for p in (p1, p2):
        p.wait_for_function("['YOU WIN!', 'YOU LOSE!'].includes(document.getElementById('status').innerText)")
    check("confirming ends the match: the one who surrendered loses, the opponent wins",
          (status(p1), status(p2)) == ('YOU LOSE!', 'YOU WIN!'), (status(p1), status(p2)))
    check("...both are told it was a surrender",
          'SURRENDERED' in p1.locator('#log').inner_text() and 'SURRENDERED' in p2.locator('#log').inner_text())
    p1.wait_for_function("document.getElementById('user-badge-text').innerText.includes('L:1')")
    p2.wait_for_function("document.getElementById('user-badge-text').innerText.includes('W:1')")
    check("...the result is saved (L:1 / W:1 badges)", True)
    check("...and the button disappears", p1.locator('#surrender-btn').is_hidden() and p2.locator('#surrender-btn').is_hidden())
    unexpected = real_errors(errors)
    check("no JavaScript errors or unexpected dialogs", unexpected == [], unexpected)
    ctx1.close()
    ctx2.close()


def test_invulnerable_enemy_is_greyed_out_and_cant_be_picked(browser, url):
    """ENG-4 (Step 28): after Afterimage, that character is untargetable -- greyed out
    while choosing a single-target attack; clicking it explains why and queues nothing."""
    errors = []
    # The second player needs an AFFORDABLE single-target attack, which depends on their random Ki dice.
    # If the dice don't allow it, start a fresh match (a real bug fails every attempt; bad dice don't repeat).
    picked, attempts = None, 0
    while picked is None and attempts < 5:
        attempts += 1
        ctx1, p1, _ = new_player(browser, url, errors, f'mu{attempts}')
        ctx2, p2, _ = new_player(browser, url, errors, f'nu{attempts}')
        find_match(p1, [0, 1, 2])
        find_match(p2, [2, 3, 4])
        for p in (p1, p2):
            p.wait_for_selector('#game-screen', state='visible')
            p.wait_for_function("document.querySelectorAll('#my-team .char-card').length === 3")
        first, second = (p1, p2) if is_my_turn(p1) else (p2, p1)

        first.locator('#my-team .char-card').nth(0).locator('.skill-btn:not([disabled])', has_text='Untargetable').click()
        first.locator('#my-team .char-card').nth(0).locator('.char-img').click(position={'x': 12, 'y': 100})
        first.wait_for_selector('#my-team .char-card >> nth=0 >> .cancel-btn')
        end_turn(first)
        second.wait_for_selector('#end-turn', state='visible')
        second.wait_for_function(
            "document.querySelectorAll('#enemy-team .char-card')[0].querySelector('.status-badge, [class*=status]')")

        buttons = second.locator('#my-team .skill-btn:not([disabled])', has_text='Dmg')
        for j in range(buttons.count()):
            buttons.nth(j).click()
            guarded_class = second.locator('#enemy-team .char-card').nth(0).get_attribute('class') or ''
            if second.locator('#instruction').inner_text() == 'SELECT AN ENEMY' and 'untargetable' in guarded_class:
                picked = buttons.nth(j).inner_text().splitlines()[0]
                break
        if picked is None:
            ctx1.close()
            ctx2.close()
    print(f"    (needed {attempts} match(es) to get an affordable single-target attack -- random Ki dice)")
    check("choosing a single-target attack greys out the invulnerable enemy", picked is not None, picked)
    guarded = second.locator('#enemy-team .char-card').nth(0)
    second.wait_for_timeout(400)   # .char-card fades with a 0.2 s transition
    opacity =float(guarded.evaluate("el => getComputedStyle(el).opacity")) if picked else 1.0
    check("...visibly (faded, no targeting pulse)", opacity < 0.6, opacity)
    log_lines = second.locator('#log div').count()
    guarded.locator('.char-img').click(position={'x': 12, 'y': 100})
    second.wait_for_timeout(400)
    check("clicking it explains why instead of sending the attack",
          'IS INVULNERABLE' in second.locator('#instruction').inner_text()
          and second.locator('#my-team .cancel-btn').count() == 0 and second.locator('#log div').count() == log_lines,
          second.locator('#instruction').inner_text())
    other = second.locator('#enemy-team .char-card:not(.dead):not(.untargetable) .char-img').first
    other.click(position={'x': 12, 'y': 100})
    second.wait_for_selector('#my-team .cancel-btn')
    check("...and the attack can still be aimed at a targetable enemy", second.locator('#my-team .cancel-btn').count() == 1)
    unexpected = real_errors(errors)
    check("no JavaScript errors or unexpected dialogs", unexpected == [], unexpected)
    ctx1.close()
    ctx2.close()


TESTS = [test_full_match, test_session_survives_reload_and_logout_works, test_reload_mid_match_returns_to_the_match,
         test_reload_and_network_drop_when_goodbyes_arrive_late, test_new_login_and_lobby,
         test_new_battle_full_match, test_new_battle_targets_reload_drop_surrender, test_surrender_with_confirmation, test_invulnerable_enemy_is_greyed_out_and_cant_be_picked]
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
                        log_text = ' | '.join(page.locator('#log').inner_text()[-600:].splitlines())
                        print(f"    {label}: status={page.locator('#status').inner_text()!r} "
                              f"instruction={page.locator('#instruction').inner_text()!r} screenshot={shot}")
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
