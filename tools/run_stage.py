"""Save a command's full output and emit one summary when it exits."""

import argparse
import json
from pathlib import Path
import subprocess
from time import monotonic


def run_stage(name, log_path, command):
    started = monotonic()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("xb") as log:
        try:
            # Some cross-platform launchers reopen redirected file handles.
            # The parent owns the log file and drains a single output pipe.
            with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT) as process:
                try:
                    while chunk := process.stdout.read1(65536):
                        log.write(chunk)
                        log.flush()
                    code = process.wait()
                except KeyboardInterrupt:
                    process.kill()
                    process.wait()
                    raise
        except OSError as error:
            log.write(f"{error}\n".encode("utf-8", errors="backslashreplace"))
            code = 127
        except KeyboardInterrupt:
            code = 130

    summary = {
        "stage": name,
        "status": "ok" if code == 0 else "error",
        "exit_code": code,
        "seconds": round(monotonic() - started, 1),
        "log": log_path.as_posix(),
    }
    line = json.dumps(summary)
    status_path = log_path.with_name(log_path.name + ".status.json")
    temporary = status_path.with_suffix(".tmp")
    temporary.write_text(line + "\n", encoding="utf-8")
    temporary.replace(status_path)
    print(line, flush=True)
    return 128 - code if code < 0 else code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage")
    parser.add_argument("log", type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command
    if command[:1] == ["--"]:
        command = command[1:]
    if not command:
        parser.error("specify a command after --")
    try:
        return run_stage(args.stage, args.log, command)
    except FileExistsError:
        parser.exit(2, f"Log already exists: {args.log}. Use a new log path.\n")


if __name__ == "__main__":
    raise SystemExit(main())
