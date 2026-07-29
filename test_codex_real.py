"""
Manual integration test for CodexBackend against the real codex binary.

Run directly:
    python3 test_codex_real.py [scenario]

Scenarios:
    basic    simple prompt, verify reply + a stored Codex thread id (default)
    resume   second turn in the same chat, verify earlier context is recalled
    stale    seed a bogus thread id, verify the "no rollout found" fresh retry
    cancel   start a long task, cancel() mid-flight, verify the proc dies

Not part of the unit test suite (test_*.py is all-mocked). This drives the
actual `codex exec` CLI through CodexBackend so we can observe the real
round-trip: JSONL parsing, thread-id capture, resume, and cancellation.
"""

from __future__ import annotations

import sys
import threading
import time

import agent
from backends import CodexBackend


CWD = '/tmp'
KEY = (1, 1)
BOGUS_TID = '00000000-0000-0000-0000-000000000000'


def show(label: str, text: str, head: int = 400, tail: int = 200) -> None:
    print(f'\n=== {label} (len={len(text)}) ===')
    if len(text) <= head + tail:
        print(text)
    else:
        print(text[:head])
        print(f'\n... [{len(text) - head - tail} chars elided] ...\n')
        print(text[-tail:])


def _reset(key: tuple[int, int] = KEY) -> None:
    """Clear all per-chat state so each scenario starts clean."""
    agent.user_sessions.pop(key, None)
    agent.user_model.pop(key, None)
    agent._cancelled_keys.discard(key)
    agent.claude_active_keys.discard(key)
    agent._current_procs.pop(key, None)
    agent.user_cwd[key] = CWD


def run_backend(prompt: str, *, session: str | None = None,
                key: tuple[int, int] = KEY) -> tuple[str, str | None]:
    """Drive CodexBackend.send() once; return (reply, stored_thread_id)."""
    if session is not None:
        agent.user_sessions[key] = session
    captured: list[str] = []
    b = CodexBackend(*key)
    b.on_output = captured.append
    b.send(prompt)
    return (captured[0] if captured else ''), agent.user_sessions.get(key)


def scenario_basic() -> str:
    _reset()
    prompt = 'Reply with exactly the word READY and nothing else.'
    print(f'[basic] prompt={prompt!r}')
    t0 = time.time()
    reply, sid = run_backend(prompt)
    print(f'[basic] elapsed={time.time() - t0:.1f}s thread_id={sid!r}')
    show('reply', reply)

    assert reply and not reply.startswith('[Error]'), f'FAIL: bad reply {reply!r}'
    assert 'READY' in reply, f'FAIL: "READY" not in reply {reply!r}'
    assert sid, 'FAIL: no Codex thread id stored in user_sessions'
    print('[basic] ✅ PASS')
    return sid


def scenario_resume() -> None:
    _reset()
    print('[resume] turn 1: plant a codeword')
    _, sid = run_backend('Remember the codeword PELICAN. Reply with just: OK')
    assert sid, 'FAIL: no thread id after turn 1'
    print(f'[resume] turn 1 thread_id={sid!r}')

    print('[resume] turn 2: recall it (session persists in user_sessions)')
    reply, sid2 = run_backend('What was the codeword? Reply with just the word.')
    show('turn 2 reply', reply)

    assert 'PELICAN' in reply.upper(), f'FAIL: context lost, reply={reply!r}'
    assert sid2 == sid, f'FAIL: thread id changed {sid!r} -> {sid2!r}'
    print('[resume] ✅ PASS — context recalled, same thread id')


def scenario_stale() -> None:
    """Seed a bogus thread id and verify CodexBackend's fresh-retry: the first
    `codex exec resume` fails with "no rollout found", the backend drops the
    session and re-runs without it, yielding a real reply + a new thread id."""
    _reset()
    print(f'[stale] seeding bogus thread_id={BOGUS_TID!r}')
    t0 = time.time()
    reply, sid = run_backend('Reply with exactly the word RECOVERED.', session=BOGUS_TID)
    print(f'[stale] elapsed={time.time() - t0:.1f}s new thread_id={sid!r}')
    show('reply', reply)

    assert 'no rollout found' not in reply, 'FAIL: stale-session error surfaced to user'
    assert 'RECOVERED' in reply, f'FAIL: fresh retry did not produce a reply {reply!r}'
    assert sid and sid != BOGUS_TID, f'FAIL: expected a fresh thread id, got {sid!r}'
    print('[stale] ✅ PASS — fell back to a fresh session')


def scenario_cancel() -> None:
    _reset()
    prompt = 'Write a long, detailed 800-word essay about the ocean. Take your time.'
    print(f'[cancel] prompt={prompt!r}')
    captured: list[str] = []
    b = CodexBackend(*KEY)
    b.on_output = captured.append

    th = threading.Thread(target=lambda: b.send(prompt))
    th.start()

    # Wait until the subprocess is registered, then cancel mid-flight.
    t0 = time.time()
    while KEY not in agent._current_procs and time.time() - t0 < 30:
        time.sleep(0.1)
    proc = agent._current_procs.get(KEY)
    print(f'[cancel] proc registered after {time.time() - t0:.1f}s; cancelling…')
    cancelled = b.cancel()
    th.join(timeout=30)

    rc = proc.poll() if proc is not None else None
    print(f'[cancel] cancelled={cancelled} rc={rc} suppressed_output={not captured}')

    assert proc is not None, 'FAIL: no subprocess was ever registered'
    assert cancelled, 'FAIL: cancel() returned False'
    assert proc.poll() is not None, 'FAIL: process still running after cancel()'
    assert not captured, f'FAIL: reply not suppressed after cancel, got {captured!r}'
    print('[cancel] ✅ PASS — process killed and reply suppressed')


SCENARIOS = {
    'basic': scenario_basic,
    'resume': scenario_resume,
    'stale': scenario_stale,
    'cancel': scenario_cancel,
}


def main() -> None:
    print(f'codex binary: {agent.CODEX_BIN}  default model: {agent.CODEX_MODEL}')
    name = sys.argv[1] if len(sys.argv) > 1 else 'all'
    if name == 'all':
        scenario_basic()
        scenario_resume()
        scenario_stale()
        scenario_cancel()
        print('\n✅ All scenarios passed.')
        return
    if name not in SCENARIOS:
        print(f'unknown scenario {name!r}; choices: {sorted(SCENARIOS) + ["all"]}')
        sys.exit(2)
    SCENARIOS[name]()


if __name__ == '__main__':
    main()
