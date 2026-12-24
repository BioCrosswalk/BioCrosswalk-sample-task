#!/bin/bash
set -u
set -o pipefail
set -f
umask 022
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export PATH
export LANG=C.UTF-8 LC_ALL=C.UTF-8
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP PYTHONUSERBASE BASH_ENV ENV CDPATH GLOBIGNORE

LOG=/logs/verifier
if [ -L "$LOG" ]; then
  rm -f -- "$LOG"
fi
mkdir -p -- "$LOG" 2>/dev/null
rm -rf -- "$LOG/reward.txt" "$LOG/reward.json" "$LOG/verdict.json" "$LOG/ctrf.json" 2>/dev/null
( set -C; printf '0\n' > "$LOG/reward.txt" ) 2>/dev/null
cd / || exit 2

PY=/usr/local/bin/python3
TESTS=/tests
OUTPUT_ROOT=/app/output
TRUTH=/tests/truth.json
CHECKER=/tests/test_outputs.py
CHECK_TIMEOUT_SEC=8
EXPECTED_CHECKS="no_post_agent_writes deliverable_form answer_schema answer_values"
REPORTS="reward.txt reward.json verdict.json ctrf.json"
MODE=shared
if [ "${VERIFIER_CONTAINER:-}" = "separate" ] || [ "$(cat /etc/verifier-container 2>/dev/null)" = "separate" ]; then
  MODE=separate
fi
PRIV=""
ARRIVAL=none

WRITE_PY='
import os
import sys
folder, name = sys.argv[1], sys.argv[2]
data = sys.stdin.buffer.read(16777217)
if len(data) > 16777216:
    sys.exit("refusing to write more than 16 MiB")
dfd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
try:
    tmp = ".%s.%d.tmp" % (name, os.getpid())
    try:
        os.unlink(tmp, dir_fd=dfd)
    except FileNotFoundError:
        pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=dfd)
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view):]
        os.fchmod(fd, 0o644)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, name, src_dir_fd=dfd, dst_dir_fd=dfd)
finally:
    os.close(dfd)
'

QUIESCE_PY='
import os
import sys
import time


def processes():
    found = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit() or entry == "1":
            continue
        try:
            with open("/proc/" + entry + "/status") as handle:
                fields = {}
                for line in handle:
                    key, _, value = line.partition(":")
                    fields[key] = value.split()
        except OSError:
            continue
        uids = [int(x) for x in fields.get("Uid", [])]
        state = (fields.get("State") or ["?"])[0]
        if state not in ("Z", "X") and any(uid != 0 for uid in uids):
            found.append((int(entry), uids))
    return found


def sweep(uids):
    for uid in uids:
        child = os.fork()
        if child == 0:
            try:
                os.setgroups([])
                os.setgid(65534)
                os.setuid(uid)
                os.kill(-1, 9)
            except BaseException:
                os._exit(1)
            os._exit(0)
        os.waitpid(child, 0)


if not os.path.isdir("/proc/self"):
    print("sweep: /proc is not available, so agent processes cannot be checked")
    sys.exit(1)
stopped = set()
for attempt in range(12):
    alive = processes()
    if not alive:
        break
    uids = sorted({uid for _, ids in alive for uid in ids if uid != 0})
    stopped.update(uids)
    sweep(uids)
    time.sleep(0.25)
alive = processes()
if alive:
    shown = ", ".join("pid %d uid %s" % (pid, "/".join(str(u) for u in ids)) for pid, ids in alive[:8])
    print("sweep: %d agent processes survived: %s" % (len(alive), shown))
    sys.exit(1)
note = " (stopped uids %s)" % ", ".join(str(u) for u in sorted(stopped)) if stopped else ""
print("sweep: no agent processes left" + note)
'

TESTS_STATE_PY='
import os
import stat
import sys
root = sys.argv[1]
try:
    top = os.lstat(root)
except OSError as exc:
    print("%s cannot be inspected: %s" % (root, exc))
    sys.exit(1)
if not stat.S_ISDIR(top.st_mode) or top.st_uid != 0 or top.st_mode & 0o002:
    print("%s is not a root-owned directory closed to other users" % root)
    sys.exit(1)
problems = []
earliest = None
for folder, dirs, files in os.walk(root):
    dirs.sort()
    for name in sorted(dirs) + sorted(files):
        path = os.path.join(folder, name)
        info = os.lstat(path)
        if stat.S_ISLNK(info.st_mode):
            problems.append("%s is a symbolic link" % path)
        elif not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
            problems.append("%s is not a plain file or directory" % path)
        elif info.st_uid != 0:
            problems.append("%s belongs to uid %d, not root" % (path, info.st_uid))
        elif info.st_mode & 0o002:
            problems.append("%s is writable by every user" % path)
        elif stat.S_ISREG(info.st_mode):
            earliest = info.st_ctime_ns if earliest is None else min(earliest, info.st_ctime_ns)
if problems:
    print("; ".join(problems[:6]))
    sys.exit(1)
if earliest is None:
    print("%s holds no files" % root)
    sys.exit(1)
print(earliest)
'

DECIDE_PY='
import json
import os
import re
import stat
import sys
path, mode, expected, final = sys.argv[1], sys.argv[2], sys.argv[3].split(), sys.argv[4]
CLASS = re.compile(r"[A-Z][A-Z_]*")
FIELDS = {"status", "reward", "mode", "primary_class", "checks", "detail"}
CHECK_FIELDS = {"name", "status", "class", "detail"}


def void(error_class, detail):
    print("void %s %s" % (error_class, " ".join(str(detail).split())[:2000]))
    sys.exit(0)


def pairs(items):
    seen = {}
    for key, value in items:
        if key in seen:
            raise ValueError("the verdict repeats the key %s" % key)
        seen[key] = value
    return seen


try:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
except FileNotFoundError:
    void("CHECKER_NO_VERDICT", "the checker wrote no verdict")
except OSError as exc:
    void("VERDICT_INVALID", "the verdict cannot be opened: %s" % exc)
data = b""
try:
    info = os.fstat(fd)
    if stat.S_ISREG(info.st_mode) and info.st_size <= 4194304:
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            data += chunk
finally:
    os.close(fd)
if not data:
    void("VERDICT_INVALID", "the verdict is empty, too large or not a regular file")
try:
    verdict = json.loads(data.decode("utf-8"), object_pairs_hook=pairs)
except ValueError as exc:
    void("VERDICT_INVALID", "the verdict is not valid JSON: %s" % exc)
if not isinstance(verdict, dict) or set(verdict) != FIELDS:
    void("VERDICT_INVALID", "the verdict does not have exactly the expected fields")
if verdict["mode"] != mode:
    void("VERDICT_INVALID", "the verdict was made for mode %s, not %s" % (verdict["mode"], mode))
status = verdict["status"]
primary = verdict["primary_class"]
if status == "verifier_error":
    if isinstance(primary, str) and CLASS.fullmatch(primary):
        void(primary, verdict["detail"])
    void("CHECKER_CRASH", verdict["detail"])
checks = verdict["checks"]
if not isinstance(checks, list) or not all(isinstance(c, dict) and set(c) == CHECK_FIELDS for c in checks):
    void("VERDICT_INVALID", "the check records are malformed")
names = [c["name"] for c in checks]
if names != expected:
    void("VERDICT_INVALID", "the checks that ran (%s) are not the expected ones (%s)"
         % (" ".join(str(n) for n in names), " ".join(expected)))
reward = verdict["reward"]
statuses = [c["status"] for c in checks]
if status == "pass":
    if type(reward) is not int or reward != 1 or primary is not None:
        void("VERDICT_INVALID", "a pass verdict with an inconsistent reward or class")
    if any(s != "passed" for s in statuses) or any(c["class"] is not None for c in checks):
        void("VERDICT_INVALID", "a pass verdict in which not every check passed")
    decision = "pass"
elif status == "fail":
    failed = [c for c in checks if c["status"] == "failed"]
    if type(reward) is not int or reward != 0 or not failed:
        void("VERDICT_INVALID", "a fail verdict with an inconsistent reward or no failed check")
    if not isinstance(primary, str) or not CLASS.fullmatch(primary) or primary != failed[0]["class"]:
        void("VERDICT_INVALID", "a fail verdict whose class does not match its first failed check")
    if any(s not in ("passed", "failed", "skipped") for s in statuses):
        void("VERDICT_INVALID", "a fail verdict with an unknown check status")
    decision = "fail " + primary
else:
    void("VERDICT_INVALID", "unknown verdict status %s" % status)
body = (json.dumps(verdict, sort_keys=True, indent=2) + "\n").encode("utf-8")
out = os.open(final, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
try:
    view = memoryview(body)
    while view:
        view = view[os.write(out, view):]
finally:
    os.close(out)
print(decision)
'

VOID_PY='
import json
import sys
mode, error_class, detail = sys.argv[1], sys.argv[2], sys.argv[3]
verdict = {"status": "verifier_error", "reward": 0, "mode": mode, "primary_class": error_class,
           "checks": [], "detail": detail}
print(json.dumps(verdict, sort_keys=True, indent=2))
'

say() {
  printf '%s\n' "$*"
}

write_file() {
  "$PY" -I -S -c "$WRITE_PY" "$LOG" "$1"
}

write_zero() {
  if printf '0\n' | write_file reward.txt 2>/dev/null; then
    return 0
  fi
  rm -rf -- "$LOG/reward.txt" 2>/dev/null
  ( set -C; printf '0\n' > "$LOG/reward.txt" ) 2>/dev/null
}

clear_reports() {
  local name
  for name in $REPORTS; do
    rm -rf -- "$LOG/$name" 2>/dev/null
  done
  for name in $REPORTS; do
    if [ -e "$LOG/$name" ] || [ -L "$LOG/$name" ]; then
      return 1
    fi
  done
  return 0
}

prepare_log() {
  if [ -L "$LOG" ]; then
    rm -f -- "$LOG" || return 1
  fi
  mkdir -p -- "$LOG" 2>/dev/null || return 1
  [ -d "$LOG" ] && [ ! -L "$LOG" ]
}

fail_void() {
  trap - EXIT TERM INT HUP
  local error_class="$1"
  local detail="$2"
  local void_json
  say "VERIFIER FAULT: verifier_error: $error_class: $detail"
  prepare_log
  rm -rf -- "$LOG/reward.json" "$LOG/verdict.json" "$LOG/ctrf.json" 2>/dev/null
  write_zero || say "VERIFIER FAULT: verifier_error: REWARD_UNWRITABLE: the neutral reward could not be written"
  void_json="$("$PY" -I -S -c "$VOID_PY" "$MODE" "$error_class" "$detail" 2>/dev/null)"
  if [ -n "$void_json" ]; then
    printf '%s\n' "$void_json" | write_file verdict.json 2>/dev/null
  fi
  if [ -n "$PRIV" ] && [ -f "$PRIV/ctrf.json" ]; then
    write_file ctrf.json < "$PRIV/ctrf.json" 2>/dev/null
  fi
  if [ -n "$PRIV" ]; then
    rm -rf -- "$PRIV"
  fi
  say "verifier: reward=0 status=verifier_error class=$error_class"
  exit 2
}

on_signal() {
  fail_void SIGNAL "test.sh was interrupted by a signal"
}

on_exit() {
  fail_void UNEXPECTED_EXIT "test.sh stopped before it reached a verdict"
}

stop_agent_processes() {
  local out
  local rc
  out="$("$PY" -I -S -c "$QUIESCE_PY" 2>&1)"
  rc=$?
  say "$out"
  return "$rc"
}

if ! prepare_log; then
  say "VERIFIER FAULT: verifier_error: REWARD_UNWRITABLE: $LOG is not a usable directory"
  exit 2
fi
clear_reports || say "verifier: an old report could not be removed yet; trying again after the sweep"
write_zero || say "verifier: the neutral reward could not be rewritten safely yet; trying again after the sweep"
trap on_signal TERM INT HUP
trap on_exit EXIT
say "verifier: mode=$MODE"

uid="$(id -u 2>/dev/null || true)"
if [ "$uid" != "0" ]; then
  fail_void NOT_ROOT "test.sh runs as uid ${uid:-unknown}; it has to run as root"
fi

if [ "$MODE" = "shared" ]; then
  stop_agent_processes || fail_void QUIESCE_FAILED "agent processes are still running"
fi

prepare_log || fail_void REWARD_UNWRITABLE "$LOG is not a usable directory"
clear_reports || fail_void REWARD_UNWRITABLE "an old reward or report in $LOG could not be removed"
write_zero || fail_void REWARD_UNWRITABLE "the neutral reward could not be written"

state="$("$PY" -I -S -c "$TESTS_STATE_PY" "$TESTS" 2>&1)" || fail_void TESTS_INTEGRITY "$state"
if [ "$MODE" = "shared" ]; then
  ARRIVAL="$state"
  chmod -R go-rwx "$TESTS" || fail_void TESTS_INTEGRITY "the verifier files could not be locked"
fi

PRIV="$(mktemp -d /run/verifier.XXXXXXXX 2>/dev/null || mktemp -d /root/verifier.XXXXXXXX 2>/dev/null)"
if [ -z "$PRIV" ] || [ ! -d "$PRIV" ] || [ -L "$PRIV" ]; then
  PRIV=""
  fail_void REWARD_UNWRITABLE "no private work folder could be made"
fi
chmod 0700 "$PRIV" || fail_void REWARD_UNWRITABLE "the private work folder could not be locked"

timeout -k 5 "$CHECK_TIMEOUT_SEC" env -i PATH="$PATH" LANG=C.UTF-8 LC_ALL=C.UTF-8 \
  "$PY" -I -S "$CHECKER" --mode "$MODE" --output-root "$OUTPUT_ROOT" --truth "$TRUTH" \
  --tests-arrival-ns "$ARRIVAL" --verdict "$PRIV/verdict.json" --ctrf "$PRIV/ctrf.json" \
  > "$PRIV/checker.log" 2>&1
rc=$?
head -c 200000 "$PRIV/checker.log"
case "$rc" in
  0|3) ;;
  124|137) fail_void CHECKER_TIMEOUT "the checker ran past ${CHECK_TIMEOUT_SEC}s" ;;
  *) fail_void CHECKER_CRASH "the checker exited with status $rc" ;;
esac

decision="$("$PY" -I -S -c "$DECIDE_PY" "$PRIV/verdict.json" "$MODE" "$EXPECTED_CHECKS" "$PRIV/final.json" 2>&1)" \
  || fail_void VERDICT_INVALID "the verdict could not be checked: $decision"
read -r kind verdict_class verdict_detail <<< "$decision"
case "$kind" in
  pass|fail) ;;
  void) fail_void "${verdict_class:-VERDICT_INVALID}" "${verdict_detail:-no detail}" ;;
  *) fail_void VERDICT_INVALID "unexpected decision: $decision" ;;
esac

if [ "$MODE" = "shared" ]; then
  stop_agent_processes || fail_void QUIESCE_FAILED "agent processes came back while grading"
fi
prepare_log || fail_void REWARD_UNWRITABLE "$LOG is not a usable directory"
clear_reports || fail_void REWARD_UNWRITABLE "an old reward or report in $LOG could not be removed"
write_zero || fail_void REWARD_UNWRITABLE "the neutral reward could not be written"
write_file verdict.json < "$PRIV/final.json" || fail_void REWARD_UNWRITABLE "the verdict could not be saved"
if [ -f "$PRIV/ctrf.json" ]; then
  write_file ctrf.json < "$PRIV/ctrf.json" || fail_void REWARD_UNWRITABLE "the CTRF report could not be saved"
fi
if [ "$kind" = "pass" ]; then
  printf '1\n' | write_file reward.txt || fail_void REWARD_UNWRITABLE "the reward could not be written"
  say "verifier: reward=1 status=pass"
else
  say "verifier: reward=0 status=fail class=$verdict_class"
fi
rm -rf -- "$PRIV"
trap - EXIT TERM INT HUP
exit 0
