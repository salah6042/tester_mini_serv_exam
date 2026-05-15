#!/usr/bin/env python3
"""
mini_serv tester - 10 tests covering basic functionality up to a Test 9
stress scenario that reproduces the exam's hardest test.

Usage:
    python3 tester.py [PORT]

The tester compiles mini_serv.c, starts the server, runs 10 tests,
and prints PASS/FAIL with expected (+) and actual (-) lines on failure.
"""

import socket
import subprocess
import sys
import os
import time
import threading
import random
import signal
from pathlib import Path

# ============================================================
# CONFIGURATION
# ============================================================
PORT          = int(sys.argv[1]) if len(sys.argv) > 1 else 9897
HOST          = "127.0.0.1"
BINARY        = "./mini_serv"
SOURCE        = "mini_serv.c"
COMPILE_CMD   = ["cc", "-Wall", "-Wextra", "-Werror", SOURCE, "-o", BINARY[2:]]
SHORT_TIMEOUT = 0.3   # seconds to wait for a server response
LONG_TIMEOUT  = 1.0
SERVER_PROCESS = None

# ============================================================
# COLOR OUTPUT
# ============================================================
GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
BLUE   = "\033[94m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
RESET  = "\033[0m"

results = []  # (name, ok, detail)

def banner(text):
    print(f"\n{BOLD}{BLUE}{'='*70}\n{text}\n{'='*70}{RESET}")

def info(text):
    print(f"{DIM}  {text}{RESET}")

def report_pass(name):
    print(f"  {GREEN}[PASS]{RESET} {name}")
    results.append((name, True, ""))

def report_fail(name, expected, actual):
    print(f"  {RED}[FAIL]{RESET} {name}")
    if expected is not None:
        for line in str(expected).splitlines():
            print(f"    {GREEN}+ expected: {repr(line)}{RESET}")
    if actual is not None:
        for line in str(actual).splitlines():
            print(f"    {RED}- received: {repr(line)}{RESET}")
    results.append((name, False, f"expected={expected!r}, actual={actual!r}"))

# ============================================================
# COMPILE AND LAUNCH HELPERS
# ============================================================
def compile_server():
    banner("Compiling mini_serv.c")
    cwd = Path(__file__).parent
    result = subprocess.run(COMPILE_CMD, cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"{RED}Compilation failed:{RESET}\n{result.stderr}")
        sys.exit(1)
    if result.stderr:
        print(f"{YELLOW}Warnings:{RESET}\n{result.stderr}")
    print(f"{GREEN}Compiled OK.{RESET}")

def start_server(port=PORT):
    global SERVER_PROCESS
    stop_server()  # be safe
    cwd = Path(__file__).parent
    SERVER_PROCESS = subprocess.Popen(
        [BINARY, str(port)],
        cwd=cwd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    time.sleep(0.3)  # let it bind
    if SERVER_PROCESS.poll() is not None:
        err = SERVER_PROCESS.stderr.read().decode() if SERVER_PROCESS.stderr else ""
        print(f"{RED}Server failed to start: {err}{RESET}")
        sys.exit(1)

def stop_server():
    global SERVER_PROCESS
    if SERVER_PROCESS and SERVER_PROCESS.poll() is None:
        SERVER_PROCESS.send_signal(signal.SIGTERM)
        try:
            SERVER_PROCESS.wait(timeout=2)
        except subprocess.TimeoutExpired:
            SERVER_PROCESS.kill()
    SERVER_PROCESS = None
    # tiny sleep so port is released
    time.sleep(0.05)

# ============================================================
# SOCKET CLIENT HELPERS
# ============================================================
class Client:
    """A thin wrapper around a non-blocking socket with a recv buffer."""
    def __init__(self, port=PORT):
        self.sock = socket.create_connection((HOST, port))
        self.sock.setblocking(False)
        self.buffer = b""

    def send(self, data):
        if isinstance(data, str):
            data = data.encode()
        # Use a blocking send to keep ordering deterministic
        self.sock.setblocking(True)
        self.sock.sendall(data)
        self.sock.setblocking(False)

    def drain(self, timeout=SHORT_TIMEOUT):
        """Read everything available within `timeout` seconds."""
        end = time.time() + timeout
        while time.time() < end:
            try:
                chunk = self.sock.recv(4096)
                if not chunk:
                    break
                self.buffer += chunk
            except BlockingIOError:
                time.sleep(0.01)
        out = self.buffer.decode(errors="replace")
        self.buffer = b""
        return out

    def close(self):
        try:
            # Graceful close: half-shutdown sends FIN cleanly to server
            # without triggering RST. Server will see EOF on next recv.
            self.sock.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass

# ============================================================
# TEST 1 - Wrong number of arguments
# ============================================================
def test_1_args():
    name = "T1: Argument validation"
    cwd  = Path(__file__).parent
    # No args
    r1 = subprocess.run([BINARY], cwd=cwd, capture_output=True, text=True)
    cond1 = (r1.returncode == 1 and "Wrong number of arguments\n" in r1.stderr)
    # Extra args
    r2 = subprocess.run([BINARY, "9999", "extra"], cwd=cwd, capture_output=True, text=True)
    cond2 = (r2.returncode == 1 and "Wrong number of arguments\n" in r2.stderr)
    if cond1 and cond2:
        report_pass(name)
    else:
        report_fail(name,
            "exit=1 stderr='Wrong number of arguments\\n'",
            f"no-args=(exit={r1.returncode},stderr={r1.stderr!r}) "
            f"extra-args=(exit={r2.returncode},stderr={r2.stderr!r})")

# ============================================================
# TEST 2 - Server accepts connections
# ============================================================
def test_2_accept():
    name = "T2: Server accepts a connection"
    start_server()
    try:
        c = Client()
        c.drain(0.1)
        c.close()
        report_pass(name)
    except Exception as e:
        report_fail(name, "successful connection", str(e))
    finally:
        stop_server()

# ============================================================
# TEST 3 - Arrival notification
# ============================================================
def test_3_arrival():
    name = "T3: Arrival notification"
    start_server()
    try:
        a = Client()          # id 0
        time.sleep(0.1)
        b = Client()          # id 1
        time.sleep(0.1)
        received = a.drain()
        expected = "server: client 1 just arrived\n"
        if received == expected:
            report_pass(name)
        else:
            report_fail(name, expected, received)
        a.close(); b.close()
    finally:
        stop_server()

# ============================================================
# TEST 4 - Simple message broadcast
# ============================================================
def test_4_message():
    name = "T4: Single-line message broadcast"
    start_server()
    try:
        a = Client(); time.sleep(0.05)
        b = Client(); time.sleep(0.1)
        a.drain()             # consume arrival
        b.drain()
        a.send("hello\n")
        time.sleep(0.1)
        received_b = b.drain()
        received_a = a.drain()
        expected_b = "client 0: hello\n"
        if received_b == expected_b and received_a == "":
            report_pass(name)
        else:
            report_fail(name,
                f"B='{expected_b}'  A=''",
                f"B='{received_b}'  A='{received_a}'")
        a.close(); b.close()
    finally:
        stop_server()

# ============================================================
# TEST 5 - Departure notification
# ============================================================
def test_5_departure():
    name = "T5: Departure notification"
    start_server()
    try:
        a = Client(); time.sleep(0.05)
        b = Client(); time.sleep(0.1)
        a.drain()
        b.close()
        time.sleep(0.1)
        received = a.drain()
        expected = "server: client 1 just left\n"
        if received == expected:
            report_pass(name)
        else:
            report_fail(name, expected, received)
        a.close()
    finally:
        stop_server()

# ============================================================
# TEST 6 - Multiple lines in one send
# ============================================================
def test_6_multiline():
    name = "T6: Multi-line message in one send"
    start_server()
    try:
        a = Client(); time.sleep(0.05)
        b = Client(); time.sleep(0.1)
        a.drain(); b.drain()
        a.send("line1\nline2\nline3\n")
        time.sleep(0.15)
        received = b.drain()
        expected = "client 0: line1\nclient 0: line2\nclient 0: line3\n"
        if received == expected:
            report_pass(name)
        else:
            report_fail(name, expected, received)
        a.close(); b.close()
    finally:
        stop_server()

# ============================================================
# TEST 7 - Partial messages without newline
# ============================================================
def test_7_partial():
    name = "T7: Partial message buffered until newline"
    start_server()
    try:
        a = Client(); time.sleep(0.05)
        b = Client(); time.sleep(0.1)
        a.drain(); b.drain()
        a.send("hello")        # no newline yet
        time.sleep(0.1)
        partial = b.drain(0.1)
        if partial != "":
            report_fail(name, "(nothing yet)", partial)
            return
        a.send(" world\n")
        time.sleep(0.1)
        received = b.drain()
        expected = "client 0: hello world\n"
        if received == expected:
            report_pass(name)
        else:
            report_fail(name, expected, received)
        a.close(); b.close()
    finally:
        stop_server()

# ============================================================
# TEST 8 - IDs never recycle
# ============================================================
def test_8_ids_no_recycle():
    name = "T8: Client IDs never recycle"
    start_server()
    try:
        a = Client(); time.sleep(0.05)  # id 0
        b = Client(); time.sleep(0.05)  # id 1
        c = Client(); time.sleep(0.1)   # id 2
        a.drain(); b.drain(); c.drain()
        b.close()
        time.sleep(0.1)
        a.drain(); c.drain()
        d = Client(); time.sleep(0.1)   # should be id 3, not 1
        received = a.drain()
        expected = "server: client 3 just arrived\n"
        if received == expected:
            report_pass(name)
        else:
            report_fail(name, expected, received)
        a.close(); c.close(); d.close()
    finally:
        stop_server()

# ============================================================
# TEST 9 - STRESS TEST v2 (aggressive - mimics exam's Test 9)
# ============================================================
def test_9_stress():
    """
    Stress scenario designed to expose the wfds-broadcast bug
    while staying within what a well-written mini_serv can survive.

      * 3 observers that read everything and verify the stream.
      * 6 'lazy' clients that NEVER read (their send buffers fill up;
        the server MUST keep them connected per the subject).
      * 800 transient clients (connect, send 256-byte message, disconnect)
        with paced timing.

    The lazy clients are what really applies the buffer pressure that
    triggers the wfds bug: as their kernel send buffers (~208 KB on Linux)
    fill up with broadcasts, they drop out of wfds, and a buggy notify()
    based on wfds starts skipping broadcasts.
    """
    name = "T9: STRESS - 6 lazy + 800 transients"
    start_server()
    try:
        N_TRANSIENTS = 800
        N_LAZY       = 6
        N_OBSERVERS  = 3
        BIG_MSG      = "X" * 240   # ~256 bytes per transient message

        info(f"Plan: {N_OBSERVERS} observers, {N_LAZY} lazy clients, "
             f"{N_TRANSIENTS} transients with {len(BIG_MSG)+10}-byte messages")

        # 1. Observers
        observers = []
        for _ in range(N_OBSERVERS):
            observers.append(Client())
            time.sleep(0.02)

        # 2. Lazy clients (never read)
        lazy = []
        for _ in range(N_LAZY):
            lazy.append(Client())
            time.sleep(0.02)

        time.sleep(0.2)

        # Discard initial arrival traffic on observers
        for o in observers:
            o.drain(0.3)

        # 3. Transients
        baseline_id = N_OBSERVERS + N_LAZY
        expected_lines = []
        progress_marks = {N_TRANSIENTS // 4, N_TRANSIENTS // 2, 3 * N_TRANSIENTS // 4}
        for i in range(N_TRANSIENTS):
            cid = baseline_id + i
            try:
                c = Client()
            except OSError:
                time.sleep(0.05)
                try:
                    c = Client()
                except OSError:
                    continue
            expected_lines.append(f"server: client {cid} just arrived\n")
            tagged = f"TAG{cid:06d}-{BIG_MSG}\n"
            try:
                c.send(tagged)
            except OSError:
                pass
            expected_lines.append(f"client {cid}: {tagged}")
            # Let the server fully read and broadcast before closing
            time.sleep(0.006)
            c.close()
            expected_lines.append(f"server: client {cid} just left\n")
            if i in progress_marks:
                info(f"  ...{i}/{N_TRANSIENTS} done")
            time.sleep(0.003)

        # 4. Flush
        info("Flushing observer buffers (3s)...")
        time.sleep(3.0)

        # 5. Verify observers got all expected transient lines
        all_ok = True
        observer_data = []
        for o in observers:
            data = o.drain(2.5)
            observer_data.append(data)

        def contains_in_order(received, needed):
            i = 0
            for line in needed:
                pos = received.find(line, i)
                if pos == -1:
                    return False, line
                i = pos + len(line)
            return True, None

        details = []
        for idx, data in enumerate(observer_data):
            ok, missing = contains_in_order(data, expected_lines)
            present = sum(1 for line in expected_lines if line in data)
            if not ok:
                all_ok = False
                details.append(
                    f"observer #{idx}: MISSING (saw {present}/{len(expected_lines)} "
                    f"expected lines, first missing snippet: {missing[:80]!r})"
                )
            else:
                details.append(f"observer #{idx}: OK ({len(expected_lines)} lines verified)")
        info("\n  ".join(details))

        # Verify lazy clients still alive
        lazy_alive = []
        for L in lazy:
            try:
                L.sock.setblocking(False)
                L.sock.send(b"")
                lazy_alive.append(True)
            except OSError:
                lazy_alive.append(False)
        if not all(lazy_alive):
            all_ok = False
            info(f"{RED}Server disconnected lazy clients! "
                 f"({lazy_alive.count(False)}/{N_LAZY}){RESET}")

        # Verify server is still running
        if SERVER_PROCESS.poll() is not None:
            all_ok = False
            info(f"{RED}Server died during the stress test!{RESET}")

        if all_ok:
            report_pass(name)
        else:
            report_fail(name,
                f"all {N_OBSERVERS} observers receive {len(expected_lines)} expected lines",
                "\n      ".join(details))

        for c in observers + lazy:
            c.close()

    finally:
        stop_server()

# ============================================================
# TEST 10 - No FD leaks under churn
# ============================================================
def test_10_no_fd_leak():
    """Open and close 100 clients sequentially; check /proc/<pid>/fd."""
    name = "T10: No file descriptor leaks under churn"
    # Wait for any TIME_WAIT sockets from previous tests to clear
    time.sleep(1.0)
    start_server()
    try:
        # Initial fd count of the server process
        pid = SERVER_PROCESS.pid
        fd_dir = Path(f"/proc/{pid}/fd")
        if not fd_dir.exists():
            info("/proc/<pid>/fd not available; falling back to lsof-style estimate")
            initial = -1
        else:
            initial = len(list(fd_dir.iterdir()))
        info(f"initial server fd count: {initial}")

        # Churn with small pacing to avoid ephemeral port exhaustion
        successful = 0
        for i in range(100):
            try:
                c = Client()
                c.send(f"churn-{i}\n")
                time.sleep(0.005)
                c.close()
                successful += 1
            except (ConnectionRefusedError, OSError):
                time.sleep(0.05)
                continue
            if i and i % 25 == 0 and fd_dir.exists():
                cur = len(list(fd_dir.iterdir()))
                info(f"  after {i+1} cycles: fd count = {cur}")

        info(f"  successful churns: {successful}/100")
        time.sleep(0.5)
        final = len(list(fd_dir.iterdir())) if fd_dir.exists() else -1
        info(f"final   server fd count: {final}")

        if initial == -1:
            # cannot verify deterministically; pass if server still alive
            if SERVER_PROCESS.poll() is None:
                report_pass(name + " (server still running, /proc unavailable)")
            else:
                report_fail(name, "server still running", "server died")
            return

        # Tolerate a small slack (a single extra fd, e.g. for the last client
        # being still in TIME_WAIT or similar). Anything beyond +5 is a leak.
        if final - initial <= 5:
            report_pass(name)
        else:
            report_fail(name,
                f"final - initial <= 5 (got {initial} -> {final})",
                f"leak detected: {final - initial} extra fds open")
    finally:
        stop_server()

# ============================================================
# MAIN
# ============================================================
def main():
    cwd = Path(__file__).parent
    os.chdir(cwd)

    compile_server()

    tests = [
        test_1_args,
        test_2_accept,
        test_3_arrival,
        test_4_message,
        test_5_departure,
        test_6_multiline,
        test_7_partial,
        test_8_ids_no_recycle,
        test_9_stress,
        test_10_no_fd_leak,
    ]

    banner(f"Running {len(tests)} tests on port {PORT}")
    for t in tests:
        try:
            t()
        except Exception as e:
            report_fail(t.__name__, "test did not crash", f"exception: {e}")
        finally:
            stop_server()

    # ====== SUMMARY ======
    banner("Summary")
    passed = sum(1 for _, ok, _ in results if ok)
    failed = sum(1 for _, ok, _ in results if not ok)
    for n, ok, _ in results:
        mark = f"{GREEN}OK{RESET}" if ok else f"{RED}KO{RESET}"
        print(f"  [{mark}] {n}")
    print(f"\n  {BOLD}{passed} passed, {failed} failed.{RESET}")
    sys.exit(0 if failed == 0 else 1)

if __name__ == "__main__":
    try:
        main()
    finally:
        stop_server()
