#!/usr/bin/env python3
import argparse
import errno
import json
import math
import os
import stat
import sys

VERIFIER_MARKER = "verifier-only-c36493d45b698781"
OUTPUT_ROOT = "/app/output"
TRUTH_PATH = "/tests/truth.json"
DELIVERABLE = "answer.json"
MAX_DELIVERABLE_BYTES = 1048576
MAX_TRUTH_BYTES = 67108864
KINDS = ("number", "integer", "exact", "set")
ITEM_FIELDS = ("kind", "value", "crux", "familiar", "tol_abs", "tol_rel")
VALUE_CLASS_ORDER = ("FAMILIAR_METHOD", "CRUX_MISS", "WRONG_VALUE")
SHOWN = 8


class CheckFailure(Exception):
    def __init__(self, error_class, detail):
        super().__init__(error_class + ": " + detail)
        self.error_class = error_class
        self.detail = detail


class VerifierFault(Exception):
    def __init__(self, error_class, detail):
        super().__init__(error_class + ": " + detail)
        self.error_class = error_class
        self.detail = detail


def show(value):
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."


def listing(names):
    names = sorted(names, key=str)
    head = ", ".join(show(name) for name in names[:SHOWN])
    if len(names) > SHOWN:
        head += " and %d more" % (len(names) - SHOWN)
    return head


def entry_kind(mode):
    if stat.S_ISLNK(mode):
        return "symbolic link"
    if stat.S_ISDIR(mode):
        return "directory"
    if stat.S_ISREG(mode):
        return "regular file"
    if stat.S_ISFIFO(mode):
        return "named pipe"
    if stat.S_ISSOCK(mode):
        return "socket"
    return "device or special file"


def json_type(value):
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "object"
    if value is None:
        return "null"
    return type(value).__name__


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def finite(value):
    return type(value) is int or math.isfinite(value)


def whole(value):
    return type(value) is int or float(value).is_integer()


def distance(got, target):
    try:
        return float(abs(got - target))
    except OverflowError:
        return math.inf


def open_directory(path):
    parts = [part for part in path.split("/") if part]
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    walked = ""
    try:
        for part in parts:
            walked += "/" + part
            try:
                info = os.stat(part, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                raise CheckFailure("MISSING_DELIVERABLE", "%s does not exist" % walked)
            if stat.S_ISLNK(info.st_mode):
                raise CheckFailure("SYMLINK", "%s is a symbolic link; it has to be a real directory" % walked)
            if not stat.S_ISDIR(info.st_mode):
                raise CheckFailure("NOT_REGULAR_FILE", "%s is a %s where a directory was expected"
                                   % (walked, entry_kind(info.st_mode)))
            try:
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            except OSError as exc:
                if exc.errno == errno.ELOOP:
                    raise CheckFailure("SYMLINK", "%s turned into a symbolic link while it was opened" % walked)
                raise CheckFailure("NOT_REGULAR_FILE", "%s cannot be opened as a directory (%s)"
                                   % (walked, os.strerror(exc.errno)))
            os.close(fd)
            fd = child
    except BaseException:
        os.close(fd)
        raise
    return fd


def read_regular(dir_fd, name, label, limit):
    try:
        info = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        raise CheckFailure("MISSING_DELIVERABLE", "%s does not exist" % label)
    if stat.S_ISLNK(info.st_mode):
        raise CheckFailure("SYMLINK", "%s is a symbolic link; it has to be a regular file" % label)
    if not stat.S_ISREG(info.st_mode):
        raise CheckFailure("NOT_REGULAR_FILE", "%s is a %s, not a regular file" % (label, entry_kind(info.st_mode)))
    if info.st_size > limit:
        raise CheckFailure("OVERSIZED", "%s is %d bytes; the limit is %d" % (label, info.st_size, limit))
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_NOCTTY", 0)
    try:
        fd = os.open(name, flags, dir_fd=dir_fd)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise CheckFailure("SYMLINK", "%s turned into a symbolic link while it was opened" % label)
        raise CheckFailure("NOT_REGULAR_FILE", "%s cannot be opened (%s)" % (label, os.strerror(exc.errno)))
    try:
        opened = os.fstat(fd)
        if not stat.S_ISREG(opened.st_mode):
            raise CheckFailure("NOT_REGULAR_FILE", "%s is a %s, not a regular file"
                               % (label, entry_kind(opened.st_mode)))
        chunks = []
        total = 0
        while total <= limit:
            chunk = os.read(fd, min(1 << 20, limit + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
    finally:
        os.close(fd)
    if total > limit:
        raise CheckFailure("OVERSIZED", "%s grew past the limit of %d bytes while it was read" % (label, limit))
    return b"".join(chunks)


def read_path(path, limit):
    folder, name = os.path.split(path)
    fd = open_directory(folder)
    try:
        return read_regular(fd, name, path, limit)
    finally:
        os.close(fd)


def decode_utf8(data, label):
    if not data:
        raise CheckFailure("EMPTY", "%s is empty" % label)
    if data.startswith(b"\xef\xbb\xbf"):
        raise CheckFailure("ENCODING", "%s starts with a UTF-8 byte-order mark; it has to be UTF-8 without one" % label)
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise CheckFailure("ENCODING", "%s starts with a UTF-16 byte-order mark; it has to be UTF-8" % label)
    if b"\x00" in data:
        raise CheckFailure("ENCODING", "%s contains NUL bytes" % label)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CheckFailure("ENCODING", "%s is not valid UTF-8 (first bad byte at offset %d)" % (label, exc.start))
    if not text.strip():
        raise CheckFailure("EMPTY", "%s holds only whitespace" % label)
    return text


def parse_json(text, label):
    def pairs(items):
        seen = {}
        for key, value in items:
            if key in seen:
                raise CheckFailure("DUPLICATE_KEY", "%s repeats the key %s" % (label, show(key)))
            seen[key] = value
        return seen

    def constant(name):
        raise CheckFailure("NONFINITE", "%s contains %s, which is not a finite number" % (label, name))

    try:
        return json.loads(text, object_pairs_hook=pairs, parse_constant=constant)
    except RecursionError:
        raise CheckFailure("PARSE", "%s is nested too deeply" % label)
    except ValueError as exc:
        raise CheckFailure("PARSE", "%s is not valid JSON (%s)" % (label, exc))


def target_problem(kind, target):
    if kind == "number":
        if not is_number(target) or not math.isfinite(target):
            return "has to be a finite number"
    elif kind == "integer":
        if not isinstance(target, int) or isinstance(target, bool):
            return "has to be a whole number"
    elif kind == "exact":
        if not isinstance(target, (str, int, bool)) or isinstance(target, float):
            return "has to be a string, a whole number or a boolean"
    elif kind == "set":
        if not isinstance(target, list) or not all(isinstance(member, str) for member in target):
            return "has to be a list of strings"
        if len(set(target)) != len(target):
            return "lists a member twice"
    return None


def agrees(spec, target, got):
    kind = spec["kind"]
    if kind == "number":
        if not is_number(got) or not finite(got):
            return False
        allowed = max(spec.get("tol_abs", 0), spec.get("tol_rel", 0) * abs(target))
        return distance(got, target) <= allowed * (1 + 1e-9)
    if kind == "integer":
        if not is_number(got) or not finite(got) or not whole(got):
            return False
        return int(got) == target
    if kind == "exact":
        return type(got) is type(target) and got == target
    if not isinstance(got, list) or not all(isinstance(member, str) for member in got):
        return False
    return len(set(got)) == len(got) and set(got) == set(target)


def spec_problem(spec):
    if not isinstance(spec, dict):
        return "the entry is not a JSON object"
    unknown = sorted(set(spec) - set(ITEM_FIELDS))
    if unknown:
        return "unknown fields " + listing(unknown)
    kind = spec.get("kind")
    if kind not in KINDS:
        return "kind has to be one of " + ", ".join(KINDS)
    if not isinstance(spec.get("crux"), bool):
        return "crux has to be true or false"
    if "value" not in spec:
        return "value is missing"
    if kind == "number":
        for key in ("tol_abs", "tol_rel"):
            tol = spec.get(key, 0)
            if not is_number(tol) or not math.isfinite(tol) or tol < 0:
                return "%s has to be a finite number of at least 0" % key
    elif "tol_abs" in spec or "tol_rel" in spec:
        return "only number items take a tolerance"
    for name in ("value", "familiar"):
        if name in spec:
            problem = target_problem(kind, spec[name])
            if problem:
                return "%s %s" % (name, problem)
    if kind == "number" and max(spec.get("tol_abs", 0), spec.get("tol_rel", 0) * abs(spec["value"])) <= 0:
        return "a number item needs a tolerance above zero at its value (set tol_abs when the value is 0)"
    if "familiar" in spec and agrees(spec, spec["value"], spec["familiar"]):
        return "the familiar-method value would pass, so it cannot tell the familiar method apart"
    return None


def validate_truth(truth, label):
    if not isinstance(truth, dict):
        raise VerifierFault("TRUTH_INVALID", "%s is not a JSON object" % label)
    if truth.get("marker") != VERIFIER_MARKER:
        raise VerifierFault("TRUTH_INVALID", "%s does not carry this verifier's marker" % label)
    if truth.get("deliverable") != DELIVERABLE:
        raise VerifierFault("TRUTH_INVALID", "%s names the deliverable %s, but the checker reads %s"
                            % (label, show(truth.get("deliverable")), DELIVERABLE))
    items = truth.get("items")
    if not isinstance(items, dict) or not items:
        raise VerifierFault("TRUTH_INVALID", "%s has no items" % label)
    crux = 0
    crux_with_familiar = 0
    for item_id in sorted(items):
        problem = spec_problem(items[item_id])
        if problem:
            raise VerifierFault("TRUTH_INVALID", "item %s: %s" % (show(item_id), problem))
        if items[item_id]["crux"]:
            crux += 1
            if "familiar" in items[item_id]:
                crux_with_familiar += 1
    if crux == 0:
        raise VerifierFault("TRUTH_INVALID", "no item is marked as a crux item")
    if crux_with_familiar == 0:
        raise VerifierFault("TRUTH_INVALID", "no crux item records the familiar-method value")
    return items


def load_truth(path):
    try:
        text = decode_utf8(read_path(path, MAX_TRUTH_BYTES), path)
        truth = parse_json(text, path)
    except CheckFailure as failure:
        if failure.error_class == "MISSING_DELIVERABLE":
            raise VerifierFault("TRUTH_MISSING", failure.detail)
        raise VerifierFault("TRUTH_INVALID", "%s: %s" % (failure.error_class, failure.detail))
    return validate_truth(truth, path)


def check_post_agent_writes(mode, output_root, arrival_ns):
    if mode == "separate":
        return "not needed here: this verifier runs in its own container, out of reach of agent processes"
    if arrival_ns is None:
        raise VerifierFault("TESTS_INTEGRITY", "shared mode needs the time the verifier files arrived")
    try:
        fd = open_directory(output_root)
    except CheckFailure:
        return "nothing to compare: %s is not a plain directory, and deliverable_form reports why" % output_root
    try:
        try:
            info = os.stat(DELIVERABLE, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            return "nothing to compare: %s does not exist" % DELIVERABLE
    finally:
        os.close(fd)
    if info.st_ctime_ns >= arrival_ns:
        late = (info.st_ctime_ns - arrival_ns) / 1e9
        raise CheckFailure("TAMPER_AFTER_AGENT", "%s/%s changed %.3f s after the verifier files arrived, so something "
                           "was still writing after the agent stopped" % (output_root, DELIVERABLE, late))
    return "%s last changed before the verifier files arrived" % DELIVERABLE


def check_form(output_root, state):
    fd = open_directory(output_root)
    try:
        data = read_regular(fd, DELIVERABLE, output_root + "/" + DELIVERABLE, MAX_DELIVERABLE_BYTES)
    finally:
        os.close(fd)
    state["answer"] = parse_json(decode_utf8(data, DELIVERABLE), DELIVERABLE)
    return "%s is a regular UTF-8 JSON file of %d bytes" % (DELIVERABLE, len(data))


def answer_problem(spec, got):
    kind = spec["kind"]
    if kind in ("number", "integer"):
        if not is_number(got):
            return "SCHEMA", "has to be a number, not a %s" % json_type(got)
        if not finite(got):
            return "NONFINITE", "is not a finite number"
        if kind == "integer" and not whole(got):
            return "SCHEMA", "has to be a whole number"
    elif kind == "exact":
        if type(got) is not type(spec["value"]):
            return "SCHEMA", "has to be a %s, not a %s" % (json_type(spec["value"]), json_type(got))
    elif kind == "set":
        if not isinstance(got, list):
            return "SCHEMA", "has to be a list, not a %s" % json_type(got)
        if not all(isinstance(member, str) for member in got):
            return "SCHEMA", "has to list strings only"
        if len(set(got)) != len(got):
            return "SCHEMA", "lists the same member more than once"
    return None


def check_schema(items, state):
    answer = state["answer"]
    if not isinstance(answer, dict):
        raise CheckFailure("SCHEMA", "%s has to hold one JSON object keyed by item id, not a %s"
                           % (DELIVERABLE, json_type(answer)))
    missing = sorted(set(items) - set(answer))
    extra = sorted(set(answer) - set(items), key=str)
    if extra:
        note = "; %d item ids are missing as well" % len(missing) if missing else ""
        raise CheckFailure("SCHEMA", "%s has %d keys that are not item ids (%s)%s"
                           % (DELIVERABLE, len(extra), listing(extra), note))
    if missing:
        raise CheckFailure("INCOMPLETE", "%d of %d items are missing (%s)" % (len(missing), len(items), listing(missing)))
    for item_id in sorted(items):
        problem = answer_problem(items[item_id], answer[item_id])
        if problem:
            raise CheckFailure(problem[0], "item %s %s" % (show(item_id), problem[1]))
    return "all %d items are present with the right types" % len(items)


def miss_label(spec, item_id, got):
    if spec["kind"] != "number":
        return show(item_id)
    allowed = max(spec.get("tol_abs", 0), spec.get("tol_rel", 0) * abs(spec["value"]))
    return "%s (%.1fx tolerance)" % (show(item_id), distance(got, spec["value"]) / allowed)


def check_values(items, state):
    answer = state["answer"]
    misses = {name: [] for name in VALUE_CLASS_ORDER}
    for item_id in sorted(items):
        spec = items[item_id]
        got = answer[item_id]
        if agrees(spec, spec["value"], got):
            continue
        if "familiar" in spec and agrees(spec, spec["familiar"], got):
            misses["FAMILIAR_METHOD"].append(miss_label(spec, item_id, got))
        elif spec["crux"]:
            misses["CRUX_MISS"].append(miss_label(spec, item_id, got))
        else:
            misses["WRONG_VALUE"].append(miss_label(spec, item_id, got))
    found = [name for name in VALUE_CLASS_ORDER if misses[name]]
    if not found:
        return "all %d items match the reference" % len(items)
    phrases = {
        "FAMILIAR_METHOD": "%d item(s) carry the familiar method's answer instead of the right one",
        "CRUX_MISS": "%d crux item(s) are wrong",
        "WRONG_VALUE": "%d other item(s) are outside tolerance",
    }
    parts = []
    for name in found:
        labels = misses[name]
        shown = ", ".join(labels[:SHOWN]) + (" and %d more" % (len(labels) - SHOWN) if len(labels) > SHOWN else "")
        parts.append((phrases[name] % len(labels)) + " (" + shown + ")")
    detail = parts[0] + "".join("; also %s: %s" % (name, part) for name, part in zip(found[1:], parts[1:]))
    raise CheckFailure(found[0], detail)


def fault_verdict(mode, fault):
    return {"status": "verifier_error", "reward": 0, "mode": mode, "primary_class": fault.error_class,
            "checks": [], "detail": fault.detail}


def evaluate(args):
    try:
        items = load_truth(args.truth)
    except VerifierFault as fault:
        return fault_verdict(args.mode, fault)
    state = {}
    plan = (
        ("no_post_agent_writes", None,
         lambda: check_post_agent_writes(args.mode, args.output_root, args.tests_arrival_ns)),
        ("deliverable_form", None, lambda: check_form(args.output_root, state)),
        ("answer_schema", "deliverable_form", lambda: check_schema(items, state)),
        ("answer_values", "answer_schema", lambda: check_values(items, state)),
    )
    checks = []
    passed = set()
    for name, needs, run in plan:
        if needs is not None and needs not in passed:
            checks.append({"name": name, "status": "skipped", "class": None,
                           "detail": "not run because %s did not pass" % needs})
            continue
        try:
            detail = run()
        except CheckFailure as failure:
            checks.append({"name": name, "status": "failed", "class": failure.error_class, "detail": failure.detail})
            continue
        except VerifierFault as fault:
            return fault_verdict(args.mode, fault)
        checks.append({"name": name, "status": "passed", "class": None, "detail": detail})
        passed.add(name)
    failed = [check for check in checks if check["status"] == "failed"]
    if failed:
        return {"status": "fail", "reward": 0, "mode": args.mode, "primary_class": failed[0]["class"],
                "checks": checks, "detail": failed[0]["detail"]}
    return {"status": "pass", "reward": 1, "mode": args.mode, "primary_class": None, "checks": checks,
            "detail": "every check passed"}


def ctrf_report(verdict):
    tests = []
    if verdict["status"] == "verifier_error":
        tests.append({"name": "verifier", "status": "other", "duration": 0,
                      "message": "verifier_error: %s: %s" % (verdict["primary_class"], verdict["detail"])})
    for check in verdict["checks"]:
        message = check["detail"] if check["status"] != "failed" else "%s: %s" % (check["class"], check["detail"])
        tests.append({"name": check["name"], "status": check["status"], "duration": 0, "message": message})
    counts = {status: sum(1 for test in tests if test["status"] == status)
              for status in ("passed", "failed", "skipped", "other")}
    summary = {"tests": len(tests), "passed": counts["passed"], "failed": counts["failed"],
               "skipped": counts["skipped"], "pending": 0, "other": counts["other"], "start": 0, "stop": 0}
    return {"results": {"tool": {"name": "test_outputs.py"}, "summary": summary, "tests": tests}}


def report(verdict):
    if verdict["status"] == "verifier_error":
        print("verifier_error: %s: %s" % (verdict["primary_class"], verdict["detail"]))
    labels = {"passed": "PASS", "failed": "FAIL", "skipped": "SKIP"}
    for check in verdict["checks"]:
        if check["status"] == "failed":
            print("FAIL %s: %s: %s" % (check["name"], check["class"], check["detail"]))
        else:
            print("%s %s: %s" % (labels[check["status"]], check["name"], check["detail"]))
    print("checker: status=%s class=%s" % (verdict["status"], verdict["primary_class"] or "none"))


def write_exclusive(path, payload):
    data = (json.dumps(payload, sort_keys=True, indent=2) + "\n").encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view):]
    finally:
        os.close(fd)


def parse_args(argv):
    parser = argparse.ArgumentParser(prog="test_outputs.py")
    parser.add_argument("--mode", choices=("shared", "separate"), required=True)
    parser.add_argument("--output-root", default=OUTPUT_ROOT)
    parser.add_argument("--truth", default=TRUTH_PATH)
    parser.add_argument("--tests-arrival-ns", default="none")
    parser.add_argument("--verdict", required=True)
    parser.add_argument("--ctrf", required=True)
    args = parser.parse_args(argv)
    args.tests_arrival_ns = None if args.tests_arrival_ns == "none" else int(args.tests_arrival_ns)
    return args


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        verdict = evaluate(args)
    except Exception as exc:
        verdict = fault_verdict(args.mode, VerifierFault("CHECKER_CRASH", "%s: %s" % (type(exc).__name__, exc)))
    report(verdict)
    write_exclusive(args.verdict, verdict)
    write_exclusive(args.ctrf, ctrf_report(verdict))
    return 3 if verdict["status"] == "verifier_error" else 0


if __name__ == "__main__":
    sys.exit(main())
