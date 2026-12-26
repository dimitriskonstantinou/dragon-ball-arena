"""
Builds and checks the new interface (web/: React + TypeScript + Vite), Step 46. Run from the repo root:

    python tools/check_web.py        (python tests.py runs it as the `web` suite)

Uses the local Node.js only when it is the same major version as the production image (24, npm 11), otherwise
the same build in a node:24 Docker container -- so every machine builds with the same npm. (npm 10 reads the
lock file's `overrides` differently and refuses it: that failed on GitHub's runner in Step 47.) Checks: exact versions from the lock file
(npm ci), 0 known vulnerabilities, the TypeScript check, the production build, its size, and that the build
loads nothing from another site. Leaves web/dist for the browser tests and the dev server (/next/).
Prints PASS/FAIL lines like the other suites; exit code 1 on any failure.
"""
import glob
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, 'web')
NODE_IMAGE = 'node:24.11.1-slim'
MIN_NODE = (24, 0)     # = NODE_IMAGE's major; see the docstring
FAILURES = []


def check(name, condition, detail=""):
    if condition:
        print(f"  PASS: {name}", flush=True)
    else:
        FAILURES.append(name)
        print(f"  FAIL: {name}  {detail}", flush=True)


def local_node():
    node = shutil.which('node')
    if not node:
        return False
    version = subprocess.run([node, '--version'], capture_output=True, text=True).stdout.strip()
    m = re.match(r'v(\d+)\.(\d+)', version)
    return bool(m) and (int(m.group(1)), int(m.group(2))) >= MIN_NODE


class Result:
    def __init__(self, returncode, stdout, stderr=''):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


def npm(args):
    p = subprocess.run([shutil.which('npm') or 'npm', *args], cwd=WEB, capture_output=True, text=True, encoding='utf-8',
                       errors='replace', timeout=900, shell=(os.name == 'nt'))
    return Result(p.returncode, p.stdout, p.stderr)


# In the container on a COPY of web/ (without node_modules): its Linux packages must never replace the host's own in
# the shared folder (that broke the Windows build once). Only dist/ comes back.
CONTAINER_SCRIPT = (
    'cp -r /src /w && rm -rf /w/node_modules /w/dist && cd /w && '
    '{ npm ci --no-fund --no-audit > /out/ci.log 2>&1; echo $? > /out/ci.exit; } ; '
    'npm audit --json > /out/audit.json 2>/dev/null ; '
    '{ npm run build > /out/build.log 2>&1; echo $? > /out/build.exit; } ; '
    '{ npm test > /out/test.log 2>&1; echo $? > /out/test.exit; } ; '
    'mkdir -p /out/dist && cp -r dist/. /out/dist/ 2>/dev/null ; true')


def in_container():
    """(ci, audit, build, test) results from one container run; copies the build into web/dist."""
    out = tempfile.mkdtemp(prefix='dba_web_')
    run = subprocess.run(['docker', 'run', '--rm', '-v', f'{WEB}:/src:ro', '-v', f'{out}:/out', NODE_IMAGE, 'sh', '-c',
                          CONTAINER_SCRIPT], capture_output=True, text=True, encoding='utf-8', errors='replace',
                         timeout=1200, env=dict(os.environ, MSYS_NO_PATHCONV='1'))

    def read(name, default=''):
        try:
            return open(os.path.join(out, name), encoding='utf-8', errors='replace').read()
        except OSError:
            return default
    code = lambda name: int(read(name, '1').strip() or 1)
    results = (Result(code('ci.exit'), read('ci.log'), run.stderr[-400:]), Result(0, read('audit.json')),
               Result(code('build.exit'), read('build.log')), Result(code('test.exit'), read('test.log')))
    dist = os.path.join(WEB, 'dist')
    shutil.rmtree(dist, ignore_errors=True)
    if os.path.isdir(os.path.join(out, 'dist')):
        shutil.copytree(os.path.join(out, 'dist'), dist)
    shutil.rmtree(out, ignore_errors=True)
    return results


def main():
    use_docker = not local_node()
    print(f"web: using {'Docker ' + NODE_IMAGE if use_docker else 'local Node.js'}", flush=True)
    if use_docker and not shutil.which('docker'):
        print("  FAIL: neither Node.js >= 24 nor Docker is available")
        sys.exit(1)

    lock = json.load(open(os.path.join(WEB, 'package-lock.json'), encoding='utf-8'))
    pinned = json.load(open(os.path.join(WEB, 'package.json'), encoding='utf-8'))
    exact = all(re.fullmatch(r'\d+\.\d+\.\d+', v) for part in ('dependencies', 'devDependencies')
                for v in pinned.get(part, {}).values())
    check("every package is pinned to an exact version", exact, pinned)
    check("the lock file records an integrity hash for every downloaded package",
          all(p.get('integrity') for name, p in lock['packages'].items() if name and not p.get('link')))

    if use_docker:
        ci, audit, build, unit = in_container()
    else:
        ci = npm(['ci', '--no-fund', '--no-audit'])
        audit = npm(['audit', '--json'])
        build = npm(['run', 'build'])
        unit = npm(['test'])
    check("npm ci installs exactly the lock file", ci.returncode == 0, (ci.stdout + ci.stderr)[-400:])
    try:
        found = json.loads(audit.stdout)['metadata']['vulnerabilities']
        total = sum(found.values())
    except (ValueError, KeyError):
        found, total = audit.stdout[-200:], -1
    check("npm audit: 0 known vulnerabilities", total == 0, found)
    check("TypeScript check + production build", build.returncode == 0, (build.stdout + build.stderr)[-800:])
    passed = re.search(r'pass (\d+)', unit.stdout)
    check(f"the interface's own tests pass ({passed.group(1) if passed else '?'}: its Ki rules give the server's answers, battle events read right)",
          unit.returncode == 0 and passed and int(passed.group(1)) >= 4, (unit.stdout + unit.stderr)[-600:])
    if build.returncode:
        sys.exit(1)

    dist = os.path.join(WEB, 'dist')
    files = [f for f in glob.glob(os.path.join(dist, '**', '*'), recursive=True) if os.path.isfile(f)]
    raw = sum(os.path.getsize(f) for f in files)
    packed = sum(len(gzip.compress(open(f, 'rb').read(), 9)) for f in files)
    print(f"  web build: {len(files)} files, {raw / 1024:.1f} KB, {packed / 1024:.1f} KB gzip", flush=True)
    check("the build stays below 120 KB gzip (React + React Router + socket.io-client + screens: ~98 KB in Step 47)", packed < 120 * 1024, packed)
    index = open(os.path.join(dist, 'index.html'), encoding='utf-8').read()
    check("the page loads its files from /assets/ (hashed names: cacheable for a year)",
          re.search(r'src="/assets/index-[\w-]+\.js"', index) is not None, index)
    texts = ''.join(open(f, encoding='utf-8', errors='replace').read() for f in files if f.endswith(('.js', '.css', '.html')))
    foreign = sorted(set(re.findall(r'(?:src|href)=["\']?(https?://[^"\' >]+)', texts) +
                         re.findall(r'url\((https?://[^)]+)\)', texts) + re.findall(r'import\(["\'](https?://[^"\']+)', texts)))
    check("nothing is loaded from another site (Step 21)", foreign == [], foreign[:5])

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S): {FAILURES}")
        sys.exit(1)
    print("Web checks passed.")


if __name__ == '__main__':
    main()
