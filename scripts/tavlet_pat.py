#!/usr/bin/env python3
"""tavlet 보드 연결 셋업 — PAT 발급·교체, MCP 등록, .tavlet.json 생성(macOS 전용, 비밀은 키체인에만 둔다).

부작용 범위: tavlet **계정의 API 토큰**(발급·폐기), 이 장비의 Claude Code MCP 설정·launchd 일정,
현재 폴더의 `.tavlet.json`·`.git/info/exclude`. 보드에는 쓰지 않는다 — 연결 시험으로 읽기 도구 `board_list_boards` 하나만 부른다.
보드 쓰기는 tavlet-tracker SKILL.md 의 승인 게이트(G5)를 거치는 MCP 도구로만 한다.

모든 것을 **보드 단위**로 나눈다. 토큰 권한이 보드 하나이므로, org 단위로 묶으면 같은 org 의 다른 프로젝트를
셋업할 때 앞 프로젝트의 토큰을 덮어쓰고 폐기한다(1.5.0 이전 구조의 결함).

  키체인  tavlet-login / <이메일>    로그인 비밀번호. 사람이 장비마다 한 번 넣는다
          tavlet-pat   / <boardId>  그 보드용 PAT. rotate 가 넣고 headers 가 읽는다
  토큰 이름  claude-mcp-<boardId>-<ComputerName>
  일정      io.tavlet.pat-rotate.<boardId>  (launchd, 매달)
  설정      ~/.config/tavlet-tracker/config.json  {"email": …}  — 비밀 없음

하위 명령:
  setup    --board B --visibility V [--email E] [--add-ignore] [--force] [--no-schedule]
           현재 폴더(프로젝트 루트)를 셋업한다: rotate → .tavlet.json → register → schedule → check
  status   [--board B]           셋업 상태를 점검한다(비밀번호·토큰·.tavlet.json·MCP 등록·일정). 아무것도 바꾸지 않는다
  rotate   --board B [--email E] [--days 90]
           로그인 → 새 PAT 발급 → 키체인 저장 → 연결 시험 → 같은 이름의 옛 토큰 폐기
  headers  --board B             MCP headersHelper. {"Authorization":"Bearer …"} 를 출력한다
  register --board B [--name tavlet]   현재 폴더에 headersHelper 방식으로 MCP 등록(local 스코프)
  check    --board B             키체인의 PAT 로 연결 시험만 한다
  schedule --board B [--email E] [--remove]   launchd 로 매달 rotate
  legacy-cleanup --org O [--email E]   1.5.0 이전의 org 단위 항목(키체인·일정·토큰)을 지운다

토큰과 비밀번호는 어떤 출력·로그·명령줄 인자에도 남기지 않는다(headers 의 stdout 만 예외 — Claude Code 가 읽는다).
종료 코드: 0 성공 · 1 실패 · 2 환경 불가 · 3 사람이 할 일 남음(비밀번호 미등록·무시 설정 없음·가시성 미지정 등)
"""
from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import platform
import plistlib
import shlex
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_BASE = "https://tavlet.io"
LOGIN_SERVICE = "tavlet-login"
PAT_SERVICE = "tavlet-pat"
UA = "tavlet-tracker-pat/2"
SCRIPT = Path(__file__).resolve()
# headersHelper·launchd 에 적을 경로. 워크트리나 볼트의 실제 경로가 아니라 설치 심링크를 쓴다 —
# 그래야 스킬을 갱신해도 등록을 다시 하지 않아도 된다
STABLE = Path.home() / ".claude/skills/tavlet-tracker/scripts/tavlet_pat.py"
ENTRY = STABLE if STABLE.exists() else SCRIPT
CONFIG = Path.home() / ".config/tavlet-tracker/config.json"
VISIBILITIES = ("PUBLIC", "INTERNAL", "PRIVATE")


class Fail(Exception):
    """사용자에게 그대로 보여 줄 실패. 비밀 값을 담지 않는다."""
    def __init__(self, msg: str, code: int = 1):
        super().__init__(msg)
        self.code = code


def todo(msg: str) -> Fail:
    """사람이 해야 할 일이 남아 멈출 때(종료 코드 3)."""
    return Fail(msg, 3)


# ── 키체인·설정 ─────────────────────────────────────────────────────────

def kc_get(service: str, account: str) -> str | None:
    r = subprocess.run(["security", "find-generic-password", "-s", service, "-a", account, "-w"],
                       capture_output=True, text=True)
    return r.stdout.rstrip("\n") if r.returncode == 0 and r.stdout.strip() else None


def kc_has(service: str, account: str) -> bool:
    # -w 없이 찾으면 값을 꺼내지 않고 있는지만 본다
    return subprocess.run(["security", "find-generic-password", "-s", service, "-a", account],
                          capture_output=True).returncode == 0


def kc_set(service: str, account: str, secret: str) -> None:
    # 값을 argv 로 넘기면 ps 에 잠깐 보인다. security -i 의 표준입력으로 넘긴다.
    # security -i 는 셸이 아니라 큰따옴표와 백슬래시 이스케이프만 안다(작은따옴표 인용은 깨진다)
    def q(v: str) -> str:
        if "\n" in v:
            raise Fail("줄바꿈이 든 값은 키체인에 넣지 않습니다")
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    cmd = f"add-generic-password -U -s {q(service)} -a {q(account)} -w {q(secret)}\n"
    r = subprocess.run(["security", "-i"], input=cmd, capture_output=True, text=True)
    # security -i 는 명령을 잘못 읽어도 0 으로 끝나므로 다시 읽어 확인한다
    if r.returncode != 0 or kc_get(service, account) != secret:
        raise Fail(f"키체인 저장 실패({service}/{account}): {(r.stderr or '').strip()[:200]}")


def kc_delete(service: str, account: str) -> bool:
    return subprocess.run(["security", "delete-generic-password", "-s", service, "-a", account],
                          capture_output=True).returncode == 0


def load_config() -> dict:
    try:
        return json.loads(CONFIG.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def save_email(email: str) -> None:
    cfg = load_config()
    if cfg.get("email") != email:
        cfg["email"] = email
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n")


def resolve_email(given: str | None) -> str:
    email = given or load_config().get("email")
    if not email:
        raise todo("로그인 이메일을 모릅니다. --email 로 한 번 알려 주세요(이후 ~/.config/tavlet-tracker/config.json 에 기억)")
    return email


def computer_name() -> str:
    r = subprocess.run(["scutil", "--get", "ComputerName"], capture_output=True, text=True)
    return (r.stdout.strip() or platform.node()).replace(" ", "-")


def token_name(board: str) -> str:
    return f"claude-mcp-{board}-{computer_name()}"


def label(key: str) -> str:
    return f"io.tavlet.pat-rotate.{key}"


# ── HTTP ────────────────────────────────────────────────────────────────

class Http:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method: str, path: str, body: object | None = None,
             headers: dict[str, str] | None = None) -> tuple[int, dict]:
        data = None if body is None else json.dumps(body).encode()
        h = {"User-Agent": UA, "Accept": "application/json, text/event-stream"}
        if data is not None:
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=h)
        try:
            with self.opener.open(req, timeout=30) as res:
                return res.status, _json(res.read())
        except urllib.error.HTTPError as e:
            return e.code, _json(e.read())
        except urllib.error.URLError as e:
            raise Fail(f"{self.base} 에 닿지 못했습니다: {e.reason}")


def _json(raw: bytes) -> dict:
    text = raw.decode("utf-8", "replace").strip()
    if text.startswith("event:") or text.startswith("data:"):  # SSE 로 올 때
        text = "\n".join(l[5:].strip() for l in text.splitlines() if l.startswith("data:"))
    try:
        v = json.loads(text) if text else {}
        return v if isinstance(v, dict) else {"value": v}
    except json.JSONDecodeError:
        return {"raw": text[:300]}


def err_text(status: int, body: dict) -> str:
    e = body.get("error")
    if isinstance(e, dict):
        return f"{status} {e.get('key') or e.get('code')}: {e.get('message')}"
    return f"{status} {body.get('code') or ''} {e or body.get('message') or body.get('raw') or ''}".strip()


# ── tavlet 작업 ──────────────────────────────────────────────────────────

def login(http: Http, email: str) -> None:
    password = kc_get(LOGIN_SERVICE, email)
    if not password:
        raise todo("키체인에 로그인 비밀번호가 없습니다. 별도 터미널에서 한 번 넣어 주세요(입력값은 화면·히스토리에 남지 않습니다):\n"
                   f"  security add-generic-password -U -s {LOGIN_SERVICE} -a {shlex.quote(email)} -w")
    status, body = http.call("POST", "/api/auth/login", {"email": email, "password": password})
    if status != 200:
        # 잠금(연속 실패)을 부르지 않도록 다시 시도하지 않는다
        raise Fail(f"로그인 실패 — {err_text(status, body)}. 비밀번호가 바뀌었으면 위 security 명령으로 다시 넣는다. "
                   "OAuth 로만 가입한 계정은 비밀번호가 없어 자동 발급을 쓸 수 없다(mcp-setup.md §2 0안)")
    if body.get("mfaRequired") or body.get("mfa"):
        raise Fail("이 계정은 추가 인증(MFA)을 요구해 자동 로그인할 수 없습니다")


def list_boards(base: str, token: str) -> list[dict]:
    status, body = Http(base).call("POST", "/api/mcp", {
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "board_list_boards", "arguments": {}},
    }, headers={"Authorization": f"Bearer {token}"})
    if status != 200 or "error" in body:
        raise Fail(f"MCP 연결 시험 실패 — {err_text(status, body)}")
    result = body.get("result") or {}
    if result.get("isError"):
        raise Fail(f"MCP 연결 시험 실패 — {str(result.get('content'))[:300]}")
    for c in result.get("content") or []:
        if c.get("type") == "text":
            v = _json(c["text"].encode())
            if isinstance(v.get("boards"), list):
                return v["boards"]
    raise Fail("MCP 연결 시험: board_list_boards 응답에서 보드 목록을 읽지 못했습니다")


def find_board(base: str, token: str, board: str) -> dict:
    boards = list_boards(base, token)
    for b in boards:
        if b.get("boardId") == board:
            return b
    raise Fail(f"연결은 되지만 이 토큰으로 보이는 보드에 {board} 가 없습니다(보드 {len(boards)}개)")


def rotate(base: str, board: str, email: str, days: int) -> dict:
    """새 PAT 를 발급해 키체인에 넣고, 시험이 통과한 뒤에만 옛 토큰을 폐기한다. 보드 정보를 돌려준다."""
    http = Http(base)
    login(http, email)
    name = token_name(board)
    status, body = http.call("POST", "/api/console/api-tokens", {
        "name": name,
        "expiresInDays": days,
        "scopes": [{"scopeType": "BOARD", "scopeId": board, "actions": ["READ", "WRITE"]}],
    })
    if status != 200 or not body.get("ok") or not body.get("token"):
        raise Fail(f"PAT 발급 실패 — {err_text(status, body)}")
    new_id, token = body["id"], body["token"]
    print(f"발급: {name} (id {new_id}, 만료 {body.get('expiresAt')})")

    old = kc_get(PAT_SERVICE, board)
    kc_set(PAT_SERVICE, board, token)
    try:
        info = find_board(base, token, board)
    except Fail:
        # 새 토큰이 안 되면 옛 토큰을 되돌리고 새 것은 폐기한다
        if old:
            kc_set(PAT_SERVICE, board, old)
        else:
            kc_delete(PAT_SERVICE, board)
        http.call("DELETE", f"/api/console/api-tokens/{new_id}")
        raise
    print(f"연결 시험: 통과(「{info.get('name')}」 {board}). 키체인 {PAT_SERVICE}/{board} 갱신")
    revoke_named(http, name, keep=new_id)
    return info


def revoke_named(http: Http, name: str, keep: str | None = None) -> int:
    status, body = http.call("GET", "/api/console/api-tokens")
    if status != 200:
        print(f"주의: 토큰 목록을 읽지 못했습니다 — {err_text(status, body)}. 콘솔에서 확인하세요")
        return 0
    stale = [t for t in body.get("tokens") or []
             if t.get("name") == name and t.get("id") != keep and not t.get("revokedAt")]
    for t in stale:
        s, b = http.call("DELETE", f"/api/console/api-tokens/{t['id']}")
        print(f"옛 토큰 폐기: {name} (id {t['id']}) → " + ("완료" if s in (200, 204) else f"실패 {err_text(s, b)}"))
    if not stale:
        print(f"폐기할 옛 토큰 없음({name})")
    return len(stale)


# ── 프로젝트 폴더 ────────────────────────────────────────────────────────

def in_git() -> bool:
    return subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], capture_output=True).returncode == 0


def gitignored(path: str) -> bool:
    return subprocess.run(["git", "check-ignore", "-q", path], capture_output=True).returncode == 0


def ensure_ignored(add: bool) -> str:
    """.tavlet.json 이 git 에 올라가지 않게 한다. 이미 무시되면 그대로 두고, 아니면 저장소 로컬 제외 파일
    (.git/info/exclude — 커밋할 거리가 생기지 않고 워크트리끼리 공유된다)에 더한다. .gitignore 는 건드리지 않는다"""
    if not in_git():
        return "git 저장소가 아니라 무시 설정 확인을 건너뜀"
    if gitignored(".tavlet.json"):
        return ".tavlet.json 은 이미 git 무시 대상"
    if not add:
        raise todo(".tavlet.json 이 git 무시 대상이 아닙니다. .git/info/exclude 에 더해도 되면 --add-ignore 를 붙여 다시 실행하세요")
    r = subprocess.run(["git", "rev-parse", "--git-common-dir"], capture_output=True, text=True)
    exclude = Path(r.stdout.strip()) / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    prev = exclude.read_text() if exclude.exists() else ""
    exclude.write_text(prev + ("" if not prev or prev.endswith("\n") else "\n")
                       + "# tavlet 보드 연결(tavlet-tracker)\n/.tavlet.json\n")
    if not gitignored(".tavlet.json"):
        raise Fail(f"{exclude} 에 더했지만 git check-ignore 가 여전히 무시하지 않습니다 — 확인이 필요합니다")
    return f"{exclude} 에 /.tavlet.json 을 더함(커밋 불필요)"


def write_tavlet_json(info: dict, base: str, visibility: str, server_name: str, force: bool) -> str:
    p = Path(".tavlet.json")
    cur: dict = {}
    if p.exists():
        try:
            cur = json.loads(p.read_text())
        except json.JSONDecodeError:
            raise Fail(".tavlet.json 이 JSON 이 아닙니다 — 고치거나 지운 뒤 다시 실행하세요")
        if cur.get("boardId") and cur["boardId"] != info["boardId"] and not force:
            raise todo(f".tavlet.json 이 다른 보드({cur['boardId']})를 가리킵니다. 바꾸려면 --force")
    new = dict(cur)  # publicBoardId 같은 선택 필드는 살린다
    new.update({
        "baseUrl": base.rstrip("/"),
        "org": (info.get("org") or {}).get("slug"),
        "workspace": (info.get("workspace") or {}).get("slug"),
        "project": (info.get("project") or {}).get("slug"),
        "projectId": info.get("projectId"),
        "boardId": info["boardId"],
        "boardVisibility": visibility,
        "boardKind": info.get("kind"),
        "mcpServerName": server_name,
    })
    changed = sorted(k for k in new if cur.get(k) != new[k])
    p.write_text(json.dumps(new, ensure_ascii=False, indent=2) + "\n")
    return f".tavlet.json {'갱신' if cur else '생성'}" + (f" — 바뀐 항목 {', '.join(changed)}" if cur and changed else "")


def register(board: str, base: str, name: str) -> None:
    helper = f"{shlex.quote(sys.executable)} {shlex.quote(str(ENTRY))} headers --board {shlex.quote(board)}"
    config = {"type": "http", "url": f"{base.rstrip('/')}/api/mcp", "headersHelper": helper}
    subprocess.run(["claude", "mcp", "remove", name, "-s", "local"], capture_output=True, text=True)
    r = subprocess.run(["claude", "mcp", "add-json", name, json.dumps(config), "-s", "local"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise Fail(f"MCP 등록 실패: {(r.stderr or r.stdout).strip()[:300]}")
    print(f"MCP 등록: {name} (local 스코프, {os.getcwd()}) — headersHelper 가 키체인 {PAT_SERVICE}/{board} 를 읽는다")


def launchd(key: str, args: list[str] | None, day: int = 1, hour: int = 10) -> str:
    lb = label(key)
    plist = Path.home() / "Library/LaunchAgents" / f"{lb}.plist"
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(plist)], capture_output=True)
    if args is None:
        existed = plist.exists()
        plist.unlink(missing_ok=True)
        return f"일정 제거: {lb}" + ("" if existed else "(없었음)")
    log = Path.home() / "Library/Logs" / f"{lb}.log"
    plist.parent.mkdir(parents=True, exist_ok=True)
    plist.write_bytes(plistlib.dumps({
        "Label": lb,
        "ProgramArguments": [sys.executable, str(ENTRY), *args],
        "StartCalendarInterval": {"Day": day, "Hour": hour, "Minute": 0},
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
    }))
    r = subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist)], capture_output=True, text=True)
    if r.returncode != 0:
        raise Fail(f"launchd 등록 실패: {r.stderr.strip()[:300]}")
    return f"일정: 매달 {day}일 {hour}시에 rotate ({lb}, 로그 {log})"


def mcp_helper(name: str) -> str | None:
    """현재 폴더의 local 스코프 MCP 항목의 headersHelper. `claude mcp get` 은 헬퍼를 보여 주지 않아 설정 파일을 읽는다"""
    try:
        d = json.loads((Path.home() / ".claude.json").read_text())
    except (OSError, json.JSONDecodeError):
        return None
    entry = (((d.get("projects") or {}).get(os.getcwd()) or {}).get("mcpServers") or {}).get(name)
    if not entry:
        return None
    return entry.get("headersHelper") or ("<정적 headers>" if entry.get("headers") else "<인증 없음>")


# ── 하위 명령 ────────────────────────────────────────────────────────────

def cmd_setup(a) -> int:
    if a.visibility is None:
        raise todo("보드 가시성을 알려 주세요: --visibility PUBLIC|INTERNAL|PRIVATE "
                   "(어떤 board_* 도구도 이 값을 돌려주지 않아 사람이 정한다. 모르면 PUBLIC — 안전 측)")
    email = resolve_email(a.email)
    gi = ensure_ignored(a.add_ignore)  # 토큰을 만들기 전에 막힐 것부터 본다
    print(gi)
    info = rotate(a.base, a.board, email, a.days)
    save_email(email)
    print(write_tavlet_json(info, a.base, a.visibility, a.name, a.force))
    register(a.board, a.base, a.name)
    if not a.no_schedule:
        print(launchd(a.board, ["rotate", "--board", a.board, "--email", email,
                                "--days", str(a.days), "--base", a.base]))
    find_board(a.base, kc_get(PAT_SERVICE, a.board) or "", a.board)
    print(f"완료: 「{info.get('name')}」 — {a.base.rstrip('/')}{info.get('url')}")
    print("이 폴더의 Claude Code 세션을 다시 시작하면 board_* 도구가 연결된다")
    return 0


def cmd_status(a) -> int:
    cfg_board = None
    if Path(".tavlet.json").exists():
        try:
            cfg_board = json.loads(Path(".tavlet.json").read_text()).get("boardId")
        except json.JSONDecodeError:
            print("✗ .tavlet.json — JSON 이 아님")
    board = a.board or cfg_board
    email = load_config().get("email")
    ok = True

    def line(good: bool, text: str):
        nonlocal ok
        ok = ok and good
        print(("✓ " if good else "✗ ") + text)

    line(bool(email), f"로그인 이메일 {email or '미설정(--email 로 setup)'}")
    if email:
        line(kc_has(LOGIN_SERVICE, email), f"키체인 {LOGIN_SERVICE}/{email}")
    line(board is not None, f".tavlet.json boardId {cfg_board or '없음'}" + (f" (인자 {a.board})" if a.board and a.board != cfg_board else ""))
    if in_git() and Path(".tavlet.json").exists():
        line(gitignored(".tavlet.json"), ".tavlet.json gitignore")
    if board:
        has = kc_has(PAT_SERVICE, board)
        line(has, f"키체인 {PAT_SERVICE}/{board}")
        if has:
            try:
                info = find_board(a.base, kc_get(PAT_SERVICE, board) or "", board)
                line(True, f"연결 시험 「{info.get('name')}」")
            except Fail as e:
                line(False, f"연결 시험 — {e}")
        helper = mcp_helper(a.name)
        good = bool(helper and f"headers --board {board}" in helper.replace("'", ""))
        line(good, f"MCP {a.name}(이 폴더, local) " + ("이 보드의 headersHelper 로 등록됨" if good
             else f"등록 상태가 다름: {helper or '미등록'}"))
        line((Path.home() / "Library/LaunchAgents" / f"{label(board)}.plist").exists(), f"일정 {label(board)}")
    return 0 if ok else 3


def cmd_rotate(a) -> int:
    rotate(a.base, a.board, resolve_email(a.email), a.days)
    return 0


def cmd_headers(a) -> int:
    key = a.board or a.org  # --org 는 1.5.0 이전 등록과의 호환용
    token = kc_get(PAT_SERVICE, key) if key else None
    if not token:
        print(f"tavlet: 키체인에 {PAT_SERVICE}/{key} 가 없습니다. tavlet_pat.py setup 을 먼저 실행하세요", file=sys.stderr)
        return 1
    print(json.dumps({"Authorization": f"Bearer {token}"}))
    return 0


def cmd_register(a) -> int:
    register(a.board, a.base, a.name)
    return 0


def cmd_check(a) -> int:
    token = kc_get(PAT_SERVICE, a.board)
    if not token:
        raise Fail(f"키체인에 {PAT_SERVICE}/{a.board} 가 없습니다")
    info = find_board(a.base, token, a.board)
    print(f"연결 시험: 통과(「{info.get('name')}」 {a.board})")
    return 0


def cmd_schedule(a) -> int:
    if a.remove:
        print(launchd(a.board, None))
        return 0
    email = resolve_email(a.email)
    print(launchd(a.board, ["rotate", "--board", a.board, "--email", email, "--days", str(a.days), "--base", a.base]))
    return 0


def cmd_legacy_cleanup(a) -> int:
    print(launchd(a.org, None))
    print(f"키체인 {PAT_SERVICE}/{a.org}: " + ("삭제" if kc_delete(PAT_SERVICE, a.org) else "없었음"))
    http = Http(a.base)
    login(http, resolve_email(a.email))
    revoke_named(http, f"claude-mcp-{a.org}-{computer_name()}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    def sp(name, board=True):
        s = sub.add_parser(name)
        s.add_argument("--base", default=DEFAULT_BASE)
        if board:
            s.add_argument("--board", required=True, help="boardId — 보드 주소 /o/{org}/{ws}/{proj}/{boardId} 의 마지막 부분")
        return s

    s = sp("setup")
    s.add_argument("--visibility", choices=VISIBILITIES)
    s.add_argument("--email"); s.add_argument("--days", type=int, default=90)
    s.add_argument("--name", default="tavlet"); s.add_argument("--add-ignore", action="store_true")
    s.add_argument("--force", action="store_true"); s.add_argument("--no-schedule", action="store_true")
    s = sp("status", board=False); s.add_argument("--board"); s.add_argument("--name", default="tavlet")
    s = sp("rotate"); s.add_argument("--email"); s.add_argument("--days", type=int, default=90)
    s = sp("headers", board=False); s.add_argument("--board"); s.add_argument("--org", help="1.5.0 이전 등록 호환")
    s = sp("register"); s.add_argument("--name", default="tavlet")
    sp("check")
    s = sp("schedule"); s.add_argument("--email"); s.add_argument("--days", type=int, default=90)
    s.add_argument("--remove", action="store_true")
    s = sp("legacy-cleanup", board=False); s.add_argument("--org", required=True); s.add_argument("--email")

    a = p.parse_args(argv)
    if sys.platform != "darwin":
        print("macOS 키체인이 필요합니다", file=sys.stderr)
        return 2
    try:
        return {"setup": cmd_setup, "status": cmd_status, "rotate": cmd_rotate, "headers": cmd_headers,
                "register": cmd_register, "check": cmd_check, "schedule": cmd_schedule,
                "legacy-cleanup": cmd_legacy_cleanup}[a.cmd](a)
    except Fail as e:
        print(f"tavlet_pat: {e}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
