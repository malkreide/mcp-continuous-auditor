#!/usr/bin/env python3
"""Generate the mutant pool that D3 (``--coverage-mode mutation``) measures against.

``improve_acceptance.py`` keeps a candidate only if it kills a mutant that the
existing suite lets live. It applies patches and does not care where they come
from; this script is the source ``improve-loop.sh`` uses when no
``IMPROVE_MUTANTS_DIR`` is given. Stdlib-only, like the rest of the harness.

One mutant is one flipped operator inside a function of the target's source:
a comparison (``==``/``!=``, ``<``/``>=``, ``in``/``not in``, ...), ``and``/``or``,
or a dropped ``not``. Nothing at module level (it would break the import, and
every test kills that) and nothing inside a ``while`` (it could loop forever).

The pool is deterministic: the same source gives the same patches with the same
names. It is capped, because every mutant costs one suite run per target SHA,
and spread over the files in turn, so one large module cannot fill it.

Exit codes: 0 = pool written, 1 = no mutant could be generated.
"""

from __future__ import annotations

import argparse
import ast
import difflib
import hashlib
import re
from collections.abc import Iterator
from pathlib import Path

FLIPS: dict[type[ast.cmpop], tuple[str, str]] = {
    ast.Eq: (r"==", "!="),
    ast.NotEq: (r"!=", "=="),
    ast.Lt: (r"<", ">="),
    ast.GtE: (r">=", "<"),
    ast.Gt: (r">", "<="),
    ast.LtE: (r"<=", ">"),
    ast.In: (r"\bin\b", "not in"),
    ast.NotIn: (r"\bnot\s+in\b", "in"),
    ast.Is: (r"\bis\b", "is not"),
    ast.IsNot: (r"\bis\s+not\b", "is"),
}

# (start byte, end byte, replacement)
Edit = tuple[int, int, bytes]


def _function_nodes(tree: ast.AST) -> Iterator[ast.AST]:
    """Every node inside a function body, without the ones inside a ``while``."""

    def walk(node: ast.AST, in_function: bool) -> Iterator[ast.AST]:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.While):
                continue
            inside = in_function or isinstance(
                node, ast.FunctionDef | ast.AsyncFunctionDef
            )
            if inside:
                yield child
            yield from walk(child, inside)

    return walk(tree, False)


def edits(source: bytes) -> list[Edit]:
    tree = ast.parse(source)
    starts = [0]
    for line in source.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))

    def begin(node: ast.expr) -> int:
        return starts[node.lineno - 1] + node.col_offset

    def end(node: ast.expr) -> int:
        assert node.end_lineno is not None and node.end_col_offset is not None
        return starts[node.end_lineno - 1] + node.end_col_offset

    def between(left: ast.expr, right: ast.expr, pattern: str, new: str) -> list[Edit]:
        lo = end(left)
        m = re.search(pattern.encode(), source[lo : begin(right)])
        return [(lo + m.start(), lo + m.end(), new.encode())] if m else []

    out: list[Edit] = []
    for node in _function_nodes(tree):
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            pattern, new = FLIPS[type(node.ops[0])]
            out += between(node.left, node.comparators[0], pattern, new)
        elif isinstance(node, ast.BoolOp) and len(node.values) == 2:
            is_and = isinstance(node.op, ast.And)
            pattern, new = (r"\band\b", "or") if is_and else (r"\bor\b", "and")
            out += between(node.values[0], node.values[1], pattern, new)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            out.append((begin(node), begin(node.operand), b""))
    return out


def _patch(rel: str, source: bytes, edit: Edit) -> str | None:
    lo, hi, new = edit
    mutated = source[:lo] + new + source[hi:]
    try:
        ast.parse(mutated)
    except SyntaxError:
        return None
    diff = "".join(
        difflib.unified_diff(
            source.decode("utf-8").splitlines(keepends=True),
            mutated.decode("utf-8").splitlines(keepends=True),
            fromfile=f"a/{rel}",
            tofile=f"b/{rel}",
            n=12,  # the writer is shown survivors; three lines say too little
        )
    )
    # difflib cannot express a missing final newline; git would reject the hunk.
    return diff if diff.endswith("\n") else None


def generate(target_dir: Path, src: str, limit: int) -> dict[str, str]:
    """``{file name: diff}``, at most `limit`, taken from the files in turn."""
    per_file: list[list[tuple[str, str]]] = []
    for path in sorted((target_dir / src).rglob("*.py")):
        source = path.read_bytes()
        rel = path.relative_to(target_dir).as_posix()
        named = []
        for edit in edits(source):
            diff = _patch(rel, source, edit)
            if diff:
                digest = hashlib.sha256(diff.encode("utf-8")).hexdigest()[:12]
                named.append((f"m-{digest}.patch", diff))
        if named:
            # By digest, not by line: otherwise only file heads are ever probed.
            per_file.append(sorted(named))
    pool: dict[str, str] = {}
    depth = 0
    while len(pool) < limit and any(depth < len(f) for f in per_file):
        for named in per_file:
            if depth < len(named) and len(pool) < limit:
                pool[named[depth][0]] = named[depth][1]
        depth += 1
    return pool


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--target-dir", required=True, help="clean target checkout")
    p.add_argument("--src", default="src", help="source root inside the target")
    p.add_argument("--out", required=True, help="directory the *.patch pool goes to")
    p.add_argument("--max", type=int, default=16, help="pool size ceiling")
    args = p.parse_args(argv)

    pool = generate(Path(args.target_dir), args.src, args.max)
    if not pool:
        print(f"MUTANTS: none generated from {args.src}/", flush=True)
        return 1
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("m-*.patch"):
        old.unlink()
    for name, diff in pool.items():
        (out / name).write_text(diff, encoding="utf-8")
    print(f"MUTANTS: {len(pool)} written to {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
