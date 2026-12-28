"""Run the repository's deterministic quality checks and write JSON evidence."""

import argparse
import ast
import json
import subprocess
import sys
from collections import Counter, defaultdict
from importlib.metadata import version
from pathlib import Path

from complexipy import file_complexity
from radon.complexity import cc_visit
from radon.metrics import mi_visit
from radon.raw import analyze

ROOT = Path(__file__).resolve().parents[1]
CORE = ("foursouls/model", "foursouls/cards", "foursouls/engine", "foursouls/rulesets")
PRODUCTION = ("foursouls", "agents")
PYTHON_DIRS = (*PRODUCTION, "tests", "scripts")
REPORT = ROOT / "reports/quality"
BASELINE = ROOT / "scripts/quality-baseline.json"
STATEMENT_WINDOW = 3
MIN_DUPLICATE_NODES = 50


def write_json(path, payload):
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def run(module, *args, allowed=(0,)):
    result = subprocess.run(
        [sys.executable, "-m", module, *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode not in allowed:
        raise SystemExit(
            f"{module} exited {result.returncode}\n{result.stdout}\n{result.stderr}"
        )
    return result.stdout


def python_files(dirs):
    return sorted(path for folder in dirs for path in (ROOT / folder).rglob("*.py"))


def relative(path):
    return Path(path).resolve().relative_to(ROOT).as_posix()


def fingerprint(path, rule, message, line):
    source = (ROOT / path).read_text(encoding="utf-8").splitlines()
    context = source[line - 1].strip() if 0 < line <= len(source) else ""
    return json.dumps([path, rule, message, context], ensure_ascii=False)


def architecture(path, tree):
    if not path.startswith(tuple(folder + "/" for folder in CORE)):
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                package = path.removesuffix(".py").split("/")[: -node.level]
                module = ".".join([*package, *([node.module] if node.module else [])])
            else:
                module = node.module or ""
            imports = [f"{module}.{alias.name}" for alias in node.names]
        else:
            continue
        for name in imports:
            if name in {"agents", "foursouls.cli"} or name.startswith(
                ("agents.", "foursouls.cli.")
            ):
                yield fingerprint(path, "adapter-import", name, node.lineno)
            if path.startswith("foursouls/model/") and name.startswith(
                ("foursouls.engine.", "foursouls.rulesets.", "foursouls.cards.")
            ):
                yield fingerprint(path, "model-dependency", name, node.lineno)


def measurements():
    modules = {}
    windows = defaultdict(list)
    violations = []
    for path in python_files(PRODUCTION):
        name = relative(path)
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, name)
        violations.extend(architecture(name, tree))
        complexity = [
            {
                "name": block.fullname,
                "cc": block.complexity,
                "line": block.lineno,
                "span": block.endline - block.lineno + 1,
            }
            for block in cc_visit(source)
            if block.letter != "C"
        ]
        modules[name] = {
            "raw": analyze(source)._asdict(),
            "mi": mi_visit(source, multi=True),
            "functions": complexity,
            "cognitive": [
                {"name": fn.name, "score": fn.complexity, "line": fn.line_start}
                for fn in file_complexity(str(path)).functions
            ],
        }
        for node in ast.walk(tree):
            for _, statements in ast.iter_fields(node):
                if (
                    not isinstance(statements, list)
                    or len(statements) < STATEMENT_WINDOW
                    or not isinstance(statements[0], ast.stmt)
                ):
                    continue
                for index in range(len(statements) - STATEMENT_WINDOW + 1):
                    group = statements[index : index + STATEMENT_WINDOW]
                    if (
                        sum(sum(1 for _ in ast.walk(statement)) for statement in group)
                        < MIN_DUPLICATE_NODES
                    ):
                        continue
                    window = tuple(ast.dump(statement) for statement in group)
                    windows[window].append((name, group[0].lineno))
    duplicates = [
        locations
        for locations in windows.values()
        if len({path for path, _ in locations}) > 1
    ]
    tests = {
        relative(path): analyze(path.read_text(encoding="utf-8"))._asdict()
        for path in python_files(("tests",))
    }
    return {
        "modules": modules,
        "test_files": tests,
        "duplicate_windows": duplicates,
    }, violations


def lint_report():
    return json.loads(
        run("ruff", "check", *PYTHON_DIRS, "--output-format=json", allowed=(0, 1))
    )


def lint_fingerprints(lint):
    return [
        fingerprint(
            relative(item["filename"]),
            item["code"],
            item["message"],
            item["location"]["row"],
        )
        for item in lint
    ]


def unformatted():
    """Name the files that Ruff would reformat, without changing them."""
    try:
        listed = run("ruff", "format", "--check", *PYTHON_DIRS, allowed=(0, 1))
    except SystemExit as stop:  # for example, a file that does not parse
        return [str(stop)]
    return [line for line in listed.splitlines() if line.startswith("Would reformat")]


def static_checks():
    REPORT.mkdir(parents=True, exist_ok=True)
    lint = lint_report()
    typing = json.loads(
        run("pyright", "--pythonpath", sys.executable, "--outputjson", allowed=(0, 1))
    )
    security = json.loads(
        run("bandit", "-qr", *PRODUCTION, "scripts", "-f", "json", allowed=(0, 1))
    )
    metrics, architecture_issues = measurements()
    versions = {
        name: version(name)
        for name in (
            "ruff",
            "pyright",
            "bandit",
            "complexipy",
            "radon",
            "coverage",
            "pytest",
            "pytest-cov",
            "pytest-xdist",
            "pydantic",
            "PyYAML",
            "vulture",
            "pip-audit",
        )
    }
    for name, data in {
        "ruff": lint,
        "pyright": typing,
        "bandit": security,
        "metrics": metrics,
        "versions": versions,
    }.items():
        write_json(REPORT / f"{name}.json", data)
    candidates = run("vulture", *PRODUCTION, allowed=(0, 3))
    (REPORT / "vulture.txt").write_text(candidates, encoding="utf-8")
    diagnostics = (
        lint_fingerprints(lint)
        + [
            fingerprint(
                relative(item["file"]),
                item.get("rule", "pyright"),
                item["message"],
                item["range"]["start"]["line"] + 1,
            )
            for item in typing["generalDiagnostics"]
        ]
        + [
            fingerprint(
                relative(item["filename"]),
                item["test_id"],
                item["issue_text"],
                item["line_number"],
            )
            for item in security["results"]
        ]
        + architecture_issues
    )
    complexity = {
        f"{path}:{function['name']}": function["cc"]
        for path, module in metrics["modules"].items()
        for function in module["functions"]
        if function["cc"] > 10
    }
    return {
        "findings": dict(Counter(diagnostics)),
        "complexity": complexity,
        "duplicate_windows": len(metrics["duplicate_windows"]),
    }


def static_failures(result, baseline):
    failures = list(
        (Counter(result["findings"]) - Counter(baseline["findings"])).elements()
    )
    for name, score in result["complexity"].items():
        if score > baseline["complexity"].get(name, 10):
            failures.append(f"Complexity increased for {name} to {score}")
    if result["duplicate_windows"] > baseline["duplicate_windows"]:
        failures.append(
            f"Duplicate statement windows increased to {result['duplicate_windows']}"
        )
    return failures + unformatted()


def coverage_bands():
    print(run("pytest", "--cov", "--cov-report=json:reports/quality/coverage.json"))
    coverage = json.loads((REPORT / "coverage.json").read_text(encoding="utf-8"))[
        "totals"
    ]
    return {
        "line": [coverage["covered_lines"], coverage["num_statements"]],
        "branch": [coverage["covered_branches"], coverage["num_branches"]],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lint-only", action="store_true", help="Run only Ruff checks")
    args = parser.parse_args()
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    if args.lint_only:
        failures = Counter(lint_fingerprints(lint_report())) - Counter(
            baseline["findings"]
        )
        failures = [*failures.elements(), *unformatted()]
        if failures:
            raise SystemExit("\n".join(failures))
        print("Ruff checks passed.")
        return

    result = static_checks()
    write_json(REPORT / "ratchet.json", result)
    failures = static_failures(result, baseline)
    if failures:
        failures.append("Coverage not measured, because a static check failed.")
        raise SystemExit("\n".join(failures))

    result["coverage"] = coverage_bands()
    write_json(REPORT / "ratchet.json", result)
    for name, (covered, total) in result["coverage"].items():
        old_covered, old_total = baseline["coverage"][name]
        if covered * old_total < old_covered * total:
            failures.append(f"{name} coverage fell to {covered}/{total}")
    if failures:
        raise SystemExit("\n".join(failures))
    print(f"Quality checks passed. Evidence written to {REPORT}")


if __name__ == "__main__":
    main()
