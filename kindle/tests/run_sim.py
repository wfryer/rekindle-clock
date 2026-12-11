#!/usr/bin/env python3
"""Simulate the Kindle buttons in a real BusyBox shell (Docker), on the Mac.

Each case gets a fresh fake Kindle drive (/mnt/us), a fresh /tmp/kindle-display,
fake Kindle tools that record every call, and a scenario for the fake curl.
The Kindle scripts are mounted read-only. Nothing touches a real Kindle, the
real Home Assistant, or the Pi.

Run from the project folder:   python3 kindle/tests/run_sim.py
Needs Docker, the busybox:1.36.1 image, and (for the end-to-end case) the
picture-maker:local image.
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
EXT = os.path.join(ROOT, "kindle", "kindle-display")
SIM = os.path.join(HERE, "sim")
BUSYBOX = "busybox:1.36.1"
HOST = "sim-server"          # fake server name; must never appear in a log
FIX_A = os.path.join(ROOT, "previews", "preview-normal.png")
FIX_B = os.path.join(ROOT, "previews", "preview-one-na.png")
RESTORE = ["lipc-set-prop com.lab126.powerd preventScreenSaver 0", "start lab126_gui", "start framework"]
BEGIN = ["lipc-set-prop com.lab126.powerd preventScreenSaver 1", "stop framework", "stop lab126_gui"]


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


MD5_A, MD5_B = md5(FIX_A), md5(FIX_B)


def conf(host=HOST, full=30, max_minutes=10):
    return (f"# test settings\nSERVER_HOST={host}\nSERVER_PORT=8099\n"
            f"MAX_MINUTES={max_minutes}\nFULL_REFRESH_EVERY={full}\n")


class Case:
    def __init__(self, name, mode="display", scenario="", minute=1, kconf=None,
                 prefill_log=0, signal=None, network=None, extra=""):
        self.name, self.mode, self.scenario, self.minute = name, mode, scenario, minute
        self.kconf = conf() if kconf is None else kconf
        self.prefill_log, self.signal, self.network, self.extra = prefill_log, signal, network, extra


def run_case(c, work):
    us = os.path.join(work, "us")
    ext = os.path.join(us, "extensions", "kindle-display")
    tmpkd = os.path.join(work, "tmpkd")
    state = os.path.join(work, "state")
    fixtures = os.path.join(work, "fixtures")
    for d in (ext, tmpkd, state, fixtures):
        os.makedirs(d)
    shutil.copy(FIX_A, os.path.join(fixtures, "a.png"))
    shutil.copy(FIX_B, os.path.join(fixtures, "b.png"))
    for f in ("config.xml", "menu.json"):
        shutil.copy(os.path.join(EXT, f), ext)
    if c.kconf is not False:
        open(os.path.join(ext, "kindle.conf"), "w").write(c.kconf)
    if c.prefill_log:
        open(os.path.join(ext, "display.log"), "w").write("old line\n" * (c.prefill_log // 9))
    open(os.path.join(state, "scenario"), "w").write(c.scenario + "\n")
    open(os.path.join(state, "calls.log"), "w").close()

    name = f"kd-sim-{os.getpid()}-{c.name}".replace(" ", "-")[:60]
    args = ["docker", "run", "--name", name,
            "-v", f"{tmpkd}:/tmp/kindle-display",
            "-v", f"{state}:/sim/state",
            "-v", f"{fixtures}:/sim/fixtures:ro",
            "-v", f"{SIM}/bin:/sim/bin:ro",
            "-v", f"{SIM}/curl:/usr/bin/curl:ro",
            "-v", f"{SIM}/setsid:/usr/bin/setsid:ro",
            "-v", f"{SIM}/driver.sh:/sim/driver.sh:ro",
            "-e", "PATH=/sim/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "-e", f"KD_MINUTE_SECONDS={c.minute}",
            "--network", c.network or "none"]
    if c.mode == "usb":
        open(os.path.join(work, "kindle.conf"), "w").write(c.kconf)
        args += ["-v", f"{EXT}/bin:/sim/ext-bin:ro", "-v", f"{work}/kindle.conf:/sim/kindle.conf:ro"]
    else:
        args += ["-v", f"{us}:/mnt/us", "-v", f"{EXT}/bin:/mnt/us/extensions/kindle-display/bin:ro"]
    driver_arg = {"display": ["display"], "double": ["display", "double"],
                  "usb": ["usb"], "fetch": ["fetch"]}[c.mode]
    args += ["-d", BUSYBOX, "sh", "/sim/driver.sh"] + driver_arg

    subprocess.run(["docker", "rm", "-f", name], capture_output=True)
    subprocess.run(args, check=True, capture_output=True)
    info = {"signal_to_gone": None}
    try:
        if c.signal:
            deadline = time.time() + 60
            while time.time() < deadline:
                if open(os.path.join(state, "calls.log")).read().count("eips ") >= 3:
                    break
                time.sleep(0.2)
            if c.signal == "INT":
                # A job started with & begins with INT ignored (POSIX), so the
                # loop cannot trap it. Check that INT changes nothing, then use TERM.
                subprocess.run(["docker", "exec", name, "sh", "-c",
                                "kill -INT $(cat /tmp/kindle-display/lock/pid)"], check=True)
                time.sleep(3)
                calls_now = open(os.path.join(state, "calls.log")).read()
                info["int_ignored"] = (os.path.isdir(os.path.join(tmpkd, "lock"))
                                       and "start framework" not in calls_now)
                info["int_status"] = subprocess.run(
                    ["docker", "exec", name, "sh", "-c",
                     "grep SigIgn /proc/$(cat /tmp/kindle-display/lock/pid)/status"],
                    capture_output=True, text=True).stdout.strip()
            t0 = time.time()
            sig = "TERM" if c.signal == "INT" else c.signal
            subprocess.run(["docker", "exec", name, "sh", "-c",
                            f"kill -{sig} $(cat /tmp/kindle-display/lock/pid)"], check=True)
            while os.path.isdir(os.path.join(tmpkd, "lock")) and time.time() - t0 < 30:
                time.sleep(0.05)
            info["signal_to_gone"] = time.time() - t0
        r = subprocess.run(["docker", "wait", name], capture_output=True, text=True, timeout=240)
        info["exit"] = r.stdout.strip()
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)

    def read(p):
        return open(p, errors="replace").read() if os.path.exists(p) else ""
    info["calls"] = [l for l in read(os.path.join(state, "calls.log")).splitlines() if l]
    info["log_us"] = read(os.path.join(ext, "display.log"))
    info["log_us_1"] = os.path.exists(os.path.join(ext, "display.log.1"))
    info["log_us_size"] = os.path.getsize(os.path.join(ext, "display.log")) if os.path.exists(os.path.join(ext, "display.log")) else 0
    info["log_ram"] = read(os.path.join(tmpkd, "display.log"))
    info["loop_out"] = read(os.path.join(tmpkd, "loop.out"))
    info["fetch_log"] = read(os.path.join(ext, "fetch_test.log"))
    info["driver"] = read(os.path.join(state, "driver.out"))
    info["bare"] = read(os.path.join(state, "bare_mountpoint_listing"))
    info["lock_left"] = os.path.isdir(os.path.join(tmpkd, "lock"))
    cur = os.path.join(tmpkd, "current.png")
    info["current_md5"] = md5(cur) if os.path.exists(cur) else None
    info["current_png"] = open(cur, "rb").read() if os.path.exists(cur) else b""
    return info


# ------------------------------------------------------------------ checks
def calls_named(info, *prefixes):
    return [l for l in info["calls"] if l.startswith(prefixes)]


def service_calls(info):
    return [l for l in info["calls"] if l.startswith(("stop ", "start ", "lipc-set-prop "))]


def eips_calls(info):
    return [l for l in info["calls"] if l.startswith("eips ")]


def check_common_changed(info, problems):
    """For runs that stopped the screen software: begin order, restore once and in order."""
    sc = service_calls(info)
    if sc[:3] != BEGIN:
        problems.append(f"start sequence wrong: {sc[:3]}")
    if sc[3:] != RESTORE:
        problems.append(f"restore not exactly once in order: {sc[3:]}")
    idx_restore = info["calls"].index(RESTORE[0]) if RESTORE[0] in info["calls"] else -1
    e = [i for i, l in enumerate(info["calls"]) if l.startswith("eips ")]
    if e and idx_restore != -1 and max(e) > idx_restore:
        problems.append("eips was called after the restore began")
    if e and "stop lab126_gui" in info["calls"] and min(e) < info["calls"].index("stop lab126_gui"):
        problems.append("painted before the screen software was stopped")
    if eips_calls(info) and not eips_calls(info)[0].startswith("eips -f -g"):
        problems.append("first paint was not a full refresh")
    if info["log_ram"].count("\nrestored\n") + info["log_ram"].startswith("restored\n") != 1:
        problems.append("'restored' not logged exactly once (RAM log)")
    if info["lock_left"]:
        problems.append("lock folder left behind")


def check_nothing_changed(info, problems):
    if service_calls(info) or eips_calls(info):
        problems.append(f"changed something it should not have: {service_calls(info) + eips_calls(info)}")
    if info["lock_left"]:
        problems.append("lock folder left behind")


def check_common(info, problems):
    for label in ("log_us", "log_ram", "fetch_log", "loop_out"):
        if HOST in info[label]:
            problems.append(f"server name appears in {label}")
    for l in cycle_lines(info):
        v = int(l.split("; sleep ")[1].split()[0])
        if not 3 <= v <= 65:
            problems.append(f"sleep {v} outside 3..65")
    for l in calls_named(info, "curl "):
        if "http://" in l and not ("--connect-timeout 5" in l and "-m 15" in l):
            problems.append(f"curl without time limits: {l}")
    if "launcher_seconds=" in info["driver"]:
        secs = float(info["driver"].split("launcher_seconds=")[1].split()[0])
        if secs > 1.0:
            problems.append(f"launcher took {secs:.2f} s (KUAL would be held up)")


def cycle_lines(info):
    return [l for l in info["log_ram"].splitlines() if l.startswith("cycle ")]


def ihdr(b):
    if b[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return (int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big"), b[24], b[25], b[28])


# ------------------------------------------------------------------ cases
def main():
    results = []
    integration_net = "kd-sim-net"
    work_root = tempfile.mkdtemp(prefix="kd-sim-")

    only = sys.argv[1:]

    def run(c, check):
        if only and c.name not in only:
            return {}
        work = os.path.join(work_root, c.name)
        os.makedirs(work)
        t0 = time.time()
        problems = []
        try:
            info = run_case(c, work)
            check_common(info, problems)
            check(info, problems)
        except Exception as e:  # report, keep going
            problems.append(f"harness error: {type(e).__name__}: {e}")
            info = {}
        results.append((c.name, not problems, time.time() - t0, problems, info))
        mark = "PASS" if not problems else "FAIL"
        print(f"{mark}  {c.name}  ({time.time() - t0:.0f} s)")
        for p in problems:
            print(f"      - {p}")
        sys.stdout.flush()
        return info

    # 1. normal run to MAX_MINUTES (minute shortened to 1 s), full refresh every 5
    def chk_normal(info, p):
        check_common_changed(info, p)
        cl = cycle_lines(info)
        if len(cl) < 6:
            p.append(f"only {len(cl)} cycles")
        for line in cl:
            n = int(line.split()[1].rstrip(":"))
            want = "full" if (n == 1 or n % 5 == 0) else "partial"
            if f"painted {want}" not in line:
                p.append(f"cycle {n} should be {want}: {line}")
            if "battery 87" not in line or "wifi CONNECTED" not in line:
                p.append(f"cycle line missing battery or wifi: {line}")
        if "time limit reached" not in info["log_ram"]:
            p.append("did not stop at the time limit")
        if info["current_md5"] != MD5_A:
            p.append("current picture is not the served picture")
        if "cycle 1:" not in info["log_us"]:
            p.append("nothing logged to the USB drive while it was mounted")
        if not all(l.endswith("md5=" + MD5_A) for l in eips_calls(info)):
            p.append("eips painted something other than the served picture")
        e = eips_calls(info)
        if sum(1 for l in e if l.startswith("eips -f -g")) != sum(1 for l in cycle_lines(info) if "painted full" in l):
            p.append("full refresh count in calls does not match the log")
    run(Case("normal-to-time-limit", scenario="PNG_MODES=ok", minute=3, kconf=conf(full=5)), chk_normal)

    # 2. server unreachable from the start: nothing must be stopped
    def chk_down_start(info, p):
        check_nothing_changed(info, p)
        if "screen software left running" not in info["log_ram"]:
            p.append("did not explain that it left the screen software running")
    run(Case("unreachable-at-start", scenario="PNG_MODES=down"), chk_down_start)

    # 3. server goes away mid-run, then comes back with a new picture
    def chk_down_mid(info, p):
        check_common_changed(info, p)
        cl = cycle_lines(info)
        kept = [l for l in cl if "kept last picture" in l]
        if len(kept) < 2:
            p.append("did not keep the last picture through the outage")
        if not all("sleep 3 (fallback)" in l for l in kept):
            p.append("no one-minute fallback sleep when the server was down")
        md5s = [l.split("md5=")[1] for l in eips_calls(info)]
        if MD5_A not in md5s or md5s[-1] != MD5_B:
            p.append(f"pictures painted: {md5s}")
        if info["current_md5"] != MD5_B:
            p.append("new picture after the outage was not kept")
    run(Case("unreachable-mid-run", scenario="PNG_MODES=ok,ok,down,down,down,ok2", minute=3), chk_down_mid)

    # 4. garbage and a too-small PNG: keep the last good picture
    def chk_garbage(info, p):
        check_common_changed(info, p)
        txt = info["log_ram"]
        if "failed (not a PNG)" not in txt:
            p.append("garbage not rejected")
        if "failed (only" not in txt:
            p.append("tiny PNG not rejected")
        md5s = [l.split("md5=")[1] for l in eips_calls(info)]
        if md5s[:1] != [MD5_A] or MD5_B not in md5s or any(m not in (MD5_A, MD5_B) for m in md5s):
            p.append(f"pictures painted: {md5s}")
        cl = cycle_lines(info)
        for l in cl[1:3]:
            if "kept last picture" not in l:
                p.append(f"bad picture was painted: {l}")
    run(Case("garbage-and-tiny", scenario="PNG_MODES=ok,garbage,tiny,ok2", minute=3), chk_garbage)

    # 5. slow server: one request times out, one is slow but in time
    def chk_slow(info, p):
        check_common_changed(info, p)
        if "failed (curl exit 28)" not in info["log_ram"]:
            p.append("timeout not reported")
        if info["current_md5"] != MD5_A:
            p.append("picture after slow fetch not kept")
    run(Case("slow-server", scenario="PNG_MODES=ok,slowfail,slowok,ok", minute=2), chk_slow)

    # 6 and 7. told to quit with TERM and INT while running
    for sig in ("TERM", "INT"):
        def chk_sig(info, p, sig=sig):
            check_common_changed(info, p)
            if info.get("signal_to_gone") is None or info["signal_to_gone"] > 3:
                p.append(f"restore after {sig} took {info.get('signal_to_gone')} s")
            if "time limit reached" in info["log_ram"]:
                p.append("ran to the time limit instead of stopping")
            if sig == "INT" and not info.get("int_ignored"):
                p.append("INT was not simply ignored (loop stopped or restored without TERM)")
            if sig == "INT":
                print(f"      note: loop's {info.get('int_status')} (bit 2 set = INT ignored); restored by the TERM sent after it")
        run(Case(f"told-to-quit-{sig}", scenario="PNG_MODES=ok", minute=60, signal=sig), chk_sig)

    # 8. a failing stop command
    def chk_fail_stop(info, p):
        check_common_changed(info, p)
        if "stage: stop framework\n  exit code: 1" not in info["log_ram"]:
            p.append("failing stop not logged")
        if len(eips_calls(info)) < 2:
            p.append("loop did not carry on after the failing stop")
    run(Case("failing-stop", scenario="PNG_MODES=ok\nFAIL_STOP=1"), chk_fail_stop)

    # 9. a failing eips
    def chk_fail_eips(info, p):
        check_common_changed(info, p)
        cl = cycle_lines(info)
        if not cl or any("eips exit 1" not in l for l in cl):
            p.append("eips failure not logged on every cycle")
        if any("painted partial" in l for l in cl):
            p.append("after a failed paint the next paint should be full")
    run(Case("failing-eips", scenario="PNG_MODES=ok\nFAIL_EIPS=1"), chk_fail_eips)

    # 10. the button tapped twice: only one loop
    def chk_double(info, p):
        check_common_changed(info, p)
        if "this tap did nothing" not in info["log_us"]:
            p.append("second tap not refused")
        if service_calls(info).count("stop framework") != 1:
            p.append("screen software stopped more than once")
    run(Case("tapped-twice", mode="double", scenario="PNG_MODES=ok"), chk_double)

    # 11. USB cable in: /mnt/us not mounted; nothing may be written under it
    def chk_usb(info, p):
        check_common_changed(info, p)
        if info["bare"].strip():
            p.append(f"wrote under the unmounted /mnt/us: {info['bare'].split()}")
        if len(cycle_lines(info)) < 3:
            p.append("loop did not run normally without /mnt/us")
    run(Case("usb-connected-no-mnt-us", mode="usb", scenario="PNG_MODES=ok"), chk_usb)

    # 12. log size cap
    def chk_cap(info, p):
        check_common_changed(info, p)
        if not info["log_us_1"]:
            p.append("big log was not rotated to display.log.1")
        if info["log_us_size"] > 100_000:
            p.append(f"display.log is {info['log_us_size']} bytes after rotation")
    run(Case("log-capped", scenario="PNG_MODES=ok", prefill_log=150_000), chk_cap)

    # 13. settings still hold the placeholder; 14. no kindle.conf at all
    def chk_badconf(info, p):
        check_nothing_changed(info, p)
        if calls_named(info, "curl "):
            p.append("asked the server with unusable settings")
        if "SERVER_HOST is not set" not in info["log_ram"]:
            p.append("placeholder not reported")
    run(Case("placeholder-settings", kconf=conf(host="your-pi-address-here")), chk_badconf)

    def chk_noconf(info, p):
        check_nothing_changed(info, p)
        if "no kindle.conf" not in info["log_us"]:
            p.append("missing kindle.conf not reported")
    run(Case("no-kindle-conf", kconf=False), chk_noconf)

    # 15 and 16. sleep clamped to 3..65
    def chk_clamp(want):
        def f(info, p):
            check_common_changed(info, p)
            cl = cycle_lines(info)
            if not cl or any(f"sleep {want} (from server)" not in l for l in cl):
                p.append(f"expected every cycle to sleep {want}: {cl[:2]}")
        return f
    run(Case("sleep-clamped-low", scenario="PNG_MODES=ok\nSECONDS_VALUE=1"), chk_clamp(3))
    run(Case("sleep-clamped-high", scenario="PNG_MODES=ok\nSECONDS_VALUE=500", minute=1), chk_clamp(65))

    # 17. fetch test, server fine; 18. fetch test, server unreachable
    def chk_fetch_ok(info, p):
        check_nothing_changed(info, p)
        t = info["fetch_log"]
        for want in ("RESULT: all checks passed", "FETCH TEST COMPLETE", "first line: ok",
                     "starts with the PNG signature: yes", "dd byte read works: yes",
                     "wc -c size works: yes", "/proc/uptime readable: yes", "launcher exited"):
            if want not in t:
                p.append(f"fetch_test.log lacks: {want}")
        if calls_named(info, "eips", "stop", "start", "lipc-set-prop"):
            p.append("fetch test changed something")
    run(Case("fetch-test-ok", mode="fetch", scenario="PNG_MODES=ok"), chk_fetch_ok)

    def chk_fetch_down(info, p):
        check_nothing_changed(info, p)
        t = info["fetch_log"]
        if "RESULT: 3 check(s) failed" not in t or "FETCH TEST COMPLETE" not in t:
            p.append("fetch test did not report the 3 failures and finish")
    run(Case("fetch-test-unreachable", mode="fetch", scenario="PNG_MODES=down\nOTHER_MODE=down"), chk_fetch_down)

    # 19. end to end with the real picture-maker container (fake curl -> wget)
    if only and "end-to-end-real-picture-maker" not in only:
        return finish(results, work_root)
    subprocess.run(["docker", "rm", "-f", "kd-sim-server"], capture_output=True)
    subprocess.run(["docker", "network", "rm", integration_net], capture_output=True)
    subprocess.run(["docker", "network", "create", integration_net], check=True, capture_output=True)
    try:
        subprocess.run(["docker", "run", "-d", "--name", "kd-sim-server", "--network", integration_net,
                        "--network-alias", HOST, "--read-only", "--tmpfs", "/tmp",
                        "-e", "HA_URL=http://ha-not-used.invalid:9", "-e", "HA_TOKEN=sim-not-a-real-token",
                        "-v", f"{ROOT}/picture-maker/config.example.yaml:/config/config.yaml:ro",
                        "picture-maker:local"], check=True, capture_output=True)
        time.sleep(2)

        def chk_real(info, p):
            check_common_changed(info, p)
            if ihdr(info["current_png"]) != (758, 1024, 8, 0, 0):
                p.append(f"picture from the real server not a 758x1024 grayscale PNG: {ihdr(info['current_png'])}")
            if not any("(from server)" in l for l in cycle_lines(info)):
                p.append("seconds-to-next-minute from the real server not used")
        run(Case("end-to-end-real-picture-maker", scenario="PNG_MODES=real", minute=1,
                 network=integration_net), chk_real)
    finally:
        subprocess.run(["docker", "rm", "-f", "kd-sim-server"], capture_output=True)
        subprocess.run(["docker", "network", "rm", integration_net], capture_output=True)

    return finish(results, work_root)


def finish(results, work_root):
    passed = sum(1 for r in results if r[1])
    if passed == len(results):
        shutil.rmtree(work_root, ignore_errors=True)
    else:
        print(f"work folders kept for inspection: {work_root}")
    print(f"\n{passed} of {len(results)} cases passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
