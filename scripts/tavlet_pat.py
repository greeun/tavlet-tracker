#!/usr/bin/env python3
"""tavlet PAT 발급·교체와 MCP 등록을 자동으로 한다(macOS 전용 — 비밀은 키체인에만 둔다).

부작용 범위: tavlet **계정의 API 토큰**(발급·폐기)과 이 장비의 Claude Code MCP 설정이다.
보드에는 쓰지 않는다 — 연결 시험으로 읽기 도구 `board_list_boards` 하나만 부른다.
보드 쓰기는 여전히 SKILL.md 의 승인 게이트(G5)를 거치는 MCP 도구로만 한다.

키체인 항목(서비스 / 계정):
  tavlet-login / <이메일>   tavlet 로그인 비밀번호. 사람이 한 번 넣는다(아래 setup 안내)
  tavlet-pat   / <org>      현재 PAT. rotate 가 넣고 headers 가 읽는다

하위 명령:
  headers  --org O                    MCP headersHelper. {"Authorization":"Bearer …"} 를 출력한다
  rotate   --org O --board B --email E [--days 90]
                                      로그인 → 새 PAT 발급 → 키체인 저장 → 연결 시험 → 같은 이름의 옛 토큰 폐기
  register --org O [--name tavlet]    이 프로젝트(현재 폴더)에 headersHelper 방식으로 MCP 를 등록한다(local 스코프)
  check    --org O [--board B]        키체인의 PAT 로 연결 시험만 한다
  schedule --org O --board B --email E [--day 1 --hour 10] [--remove]
                                      launchd 로 매달 rotate 를 돌린다

토큰과 비밀번호는 어떤 출력·로그·명령줄 인자에도 남기지 않는다(headers 의 stdout 만 예외 — Claude Code 가 읽는다).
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
UA = "tavlet-tracker-pat/1"
SCRIPT = Path(__file__).resolve()
# headersHelper·launchd 에 적을 경로. 워크트리나 볼트의 실제 경로가 아니라 설치 심링크를 쓴다 —
# 그래야 스킬을 갱신해도 등록을 다시 하지 않아도 된다
STABLE = Path.home() / ".claude/skills/tavlet-tracker/scripts/tavlet_pat.py"
ENTRY = STABLE if STABLE.exists() else SCRIPT


class Fail(Exception):
    """사용자에게 그대로 보여 줄 실패. 비밀 값을 담지 않는다."""


# ── 키체인 ──────────────────────────────────────────────────────────────

def kc_get(service: str, account: str) -> str | None:
    r = subprocess.run(["security", "find-generic-password", "-s", service, "-a", account, "-w"],
                       capture_output=True, text=True)
    return r.stdout.rstrip("\n") if r.returncode == 0 and r.stdout.strip() else None


def kc_set(service: str, account: str, secret: str) -> None:
    # 값을 argv 로 넘기면 ps 에 잠깐 보인다. security -i 의 표준입력으로 넘긴다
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


def computer_name() -> str:
    r = subprocess.run(["scutil", "--get", "ComputerName"], capture_output=True, text=True)
    return (r.stdout.strip() or platform.node()).replace(" ", "-")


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
    """오류 봉투를 짧게. 비밀은 응답에 없지만 본문 전체를 찍지 않는다."""
    e = body.get("error")
    if isinstance(e, dict):
        return f"{status} {e.get('key') or e.get('code')}: {e.get('message')}"
    return f"{status} {body.get('code') or ''} {e or body.get('message') or body.get('raw') or ''}".strip()


# ── tavlet 작업 ──────────────────────────────────────────────────────────

def login(http: Http, email: str) -> None:
    password = kc_get(LOGIN_SERVICE, email)
    if not password:
        raise Fail(f"키체인에 로그인 비밀번호가 없습니다. 한 번 넣어 주세요:\n"
                   f"  security add-generic-password -U -s {LOGIN_SERVICE} -a {shlex.quote(email)} -w")
    status, body = http.call("POST", "/api/auth/login", {"email": email, "password": password})
    if status != 200:
        # 잠금(연속 실패)을 부르지 않도록 다시 시도하지 않는다
        raise Fail(f"로그인 실패 — {err_text(status, body)}")
    if body.get("mfaRequired") or body.get("mfa"):
        raise Fail("이 계정은 추가 인증(MFA)을 요구해 자동 로그인할 수 없습니다")


def mcp_list_boards(base: str, token: str) -> list[dict]:
    http = Http(base)
    status, body = http.call("POST", "/api/mcp", {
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
            boards = v.get("boards") if isinstance(v.get("boards"), list) else v.get("value")
            if isinstance(boards, list):
                return boards
    raise Fail("MCP 연결 시험: board_list_boards 응답에서 보드 목록을 읽지 못했습니다")


def verify(base: str, token: str, board: str | None) -> int:
    boards = mcp_list_boards(base, token)
    if board and not any(b.get("boardId") == board for b in boards):
        raise Fail(f"연결은 되지만 이 토큰으로 보이는 보드에 {board} 가 없습니다(보드 {len(boards)}개)")
    return len(boards)


def cmd_headers(a) -> int:
    token = kc_get(PAT_SERVICE, a.org)
    if not token:
        print(f"tavlet: 키체인에 {PAT_SERVICE}/{a.org} 가 없습니다. tavlet_pat.py rotate 를 먼저 실행하세요",
              file=sys.stderr)
        return 1
    print(json.dumps({"Authorization": f"Bearer {token}"}))
    return 0


def cmd_rotate(a) -> int:
    http = Http(a.base)
    login(http, a.email)
    name = a.token_name or f"claude-mcp-{a.org}-{computer_name()}"
    status, body = http.call("POST", "/api/console/api-tokens", {
        "name": name,
        "expiresInDays": a.days,
        "scopes": [{"scopeType": "BOARD", "scopeId": a.board, "actions": ["READ", "WRITE"]}],
    })
    if status != 200 or not body.get("ok") or not body.get("token"):
        raise Fail(f"PAT 발급 실패 — {err_text(status, body)}")
    new_id, token = body["id"], body["token"]
    print(f"발급: {name} (id {new_id}, 접두사 {body.get('prefix')}, 만료 {body.get('expiresAt')})")

    old = kc_get(PAT_SERVICE, a.org)
    kc_set(PAT_SERVICE, a.org, token)
    try:
        n = verify(a.base, token, a.board)
    except Fail:
        # 새 토큰이 안 되면 옛 토큰을 되돌리고 새 것은 폐기한다
        if old:
            kc_set(PAT_SERVICE, a.org, old)
        http.call("DELETE", f"/api/console/api-tokens/{new_id}")
        raise
    print(f"연결 시험: 통과(보이는 보드 {n}개, {a.board} 포함). 키체인 {PAT_SERVICE}/{a.org} 갱신")

    status, body = http.call("GET", "/api/console/api-tokens")
    if status != 200:
        print(f"주의: 옛 토큰 목록을 읽지 못했습니다 — {err_text(status, body)}. 콘솔에서 확인하세요")
        return 0
    stale = [t for t in body.get("tokens") or []
             if t.get("name") == name and t.get("id") != new_id and not t.get("revokedAt")]
    for t in stale:
        s, b = http.call("DELETE", f"/api/console/api-tokens/{t['id']}")
        print(f"옛 토큰 폐기: {t['id']} (접두사 {t.get('tokenPrefix')}) → "
              + ("완료" if s in (200, 204) else f"실패 {err_text(s, b)}"))
    if not stale:
        print("폐기할 옛 토큰 없음")
    return 0


def cmd_check(a) -> int:
    token = kc_get(PAT_SERVICE, a.org)
    if not token:
        raise Fail(f"키체인에 {PAT_SERVICE}/{a.org} 가 없습니다")
    n = verify(a.base, token, a.board)
    print(f"연결 시험: 통과(보이는 보드 {n}개{', ' + a.board + ' 포함' if a.board else ''})")
    return 0


def cmd_register(a) -> int:
    helper = f"{shlex.quote(sys.executable)} {shlex.quote(str(ENTRY))} headers --org {shlex.quote(a.org)}"
    config = {"type": "http", "url": f"{a.base.rstrip('/')}/api/mcp", "headersHelper": helper}
    subprocess.run(["claude", "mcp", "remove", a.name, "-s", "local"], capture_output=True, text=True)
    r = subprocess.run(["claude", "mcp", "add-json", a.name, json.dumps(config), "-s", "local"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise Fail(f"MCP 등록 실패: {(r.stderr or r.stdout).strip()[:300]}")
    print(f"등록: {a.name} (local 스코프, 폴더 {os.getcwd()}) — headersHelper 가 키체인 {PAT_SERVICE}/{a.org} 를 읽는다")
    print("이 폴더의 Claude Code 세션을 다시 시작하면 연결된다")
    return 0


def cmd_schedule(a) -> int:
    label = f"io.tavlet.pat-rotate.{a.org}"
    plist = Path.home() / "Library/LaunchAgents" / f"{label}.plist"
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(plist)], capture_output=True)
    if a.remove:
        plist.unlink(missing_ok=True)
        print(f"일정 제거: {label}")
        return 0
    log = Path.home() / "Library/Logs" / f"{label}.log"
    plist.parent.mkdir(parents=True, exist_ok=True)
    plist.write_bytes(plistlib.dumps({
        "Label": label,
        "ProgramArguments": [sys.executable, str(ENTRY), "rotate", "--org", a.org, "--board", a.board,
                             "--email", a.email, "--days", str(a.days), "--base", a.base],
        "StartCalendarInterval": {"Day": a.day, "Hour": a.hour, "Minute": 0},
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
    }))
    r = subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist)], capture_output=True, text=True)
    if r.returncode != 0:
        raise Fail(f"launchd 등록 실패: {r.stderr.strip()[:300]}")
    print(f"일정: 매달 {a.day}일 {a.hour}시에 rotate ({label}, 로그 {log})")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp, board=False, email=False):
        sp.add_argument("--org", required=True, help="org slug(키체인 계정 이름으로도 쓴다)")
        sp.add_argument("--base", default=DEFAULT_BASE)
        if board:
            sp.add_argument("--board", required=True)
        if email:
            sp.add_argument("--email", required=True)

    common(sub.add_parser("headers"))
    r = sub.add_parser("rotate"); common(r, board=True, email=True)
    r.add_argument("--days", type=int, default=90); r.add_argument("--token-name")
    g = sub.add_parser("register"); common(g); g.add_argument("--name", default="tavlet")
    c = sub.add_parser("check"); common(c); c.add_argument("--board")
    s = sub.add_parser("schedule"); common(s, board=True, email=True)
    s.add_argument("--days", type=int, default=90)
    s.add_argument("--day", type=int, default=1); s.add_argument("--hour", type=int, default=10)
    s.add_argument("--remove", action="store_true")

    a = p.parse_args(argv)
    if sys.platform != "darwin":
        print("macOS 키체인이 필요합니다", file=sys.stderr)
        return 2
    try:
        return {"headers": cmd_headers, "rotate": cmd_rotate, "register": cmd_register,
                "check": cmd_check, "schedule": cmd_schedule}[a.cmd](a)
    except Fail as e:
        print(f"tavlet_pat: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
