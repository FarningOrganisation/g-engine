"""Find places that still refer to a project asset before it is deleted."""

from __future__ import annotations

import ast
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from io import BytesIO
import json
import os
from pathlib import Path
import tokenize

from g.persistence import JsonValue, SceneDocument
from g.project import ProjectConfig

_MAX_SCANNED_FILE_SIZE = 16 * 1024 * 1024
_RESOURCE_LOAD_METHODS = {
    "load_animation",
    "load_font",
    "load_image",
    "load_sound",
    "unload",
}
_RESOURCE_BUNDLE_KEYWORDS = {
    "animations",
    "fonts",
    "images",
    "sounds",
}


@dataclass(frozen=True)
class AssetReferenceRewrite:
    path: Path
    before: bytes
    after: bytes
    count: int


@dataclass(frozen=True)
class PythonAssetReferenceResult:
    rewrites: tuple[AssetReferenceRewrite, ...]
    ambiguous: tuple[str, ...]


def rewrite_data_asset_references(
    asset_root: Path,
    old_path: str,
    new_path: str,
    *,
    excluded_paths: Sequence[Path] = (),
) -> tuple[AssetReferenceRewrite, ...]:
    """Rewrite asset references in JSON assets other than open documents."""
    rewrites: list[AssetReferenceRewrite] = []
    excluded = {path.resolve() for path in excluded_paths}
    try:
        for path in _json_files(asset_root.resolve()):
            if path in excluded:
                continue
            try:
                before = path.read_bytes()
                data = json.loads(before)
            except (OSError, UnicodeDecodeError, ValueError):
                continue
            count = _rewrite_references(data, old_path, new_path)
            if not count:
                continue
            after = (
                json.dumps(data, indent=2, ensure_ascii=False) + "\n"
            ).encode("utf-8")
            _replace_bytes(path, after)
            rewrites.append(
                AssetReferenceRewrite(path, before, after, count)
            )
    except Exception:
        for rewrite in reversed(rewrites):
            _replace_bytes(rewrite.path, rewrite.before)
        raise
    return tuple(rewrites)


def rewrite_python_asset_references(
    asset_root: Path,
    old_path: str,
    new_path: str,
) -> PythonAssetReferenceResult:
    """Rewrite exact asset literals passed to recognized resource APIs."""
    root = asset_root.resolve()
    rewrites: list[AssetReferenceRewrite] = []
    ambiguous: list[str] = []
    try:
        for path in _python_files(root):
            try:
                before = path.read_bytes()
                encoding, _ = tokenize.detect_encoding(
                    BytesIO(before).readline
                )
                text = before.decode(encoding)
                tree = ast.parse(text, filename=str(path))
            except (OSError, SyntaxError, UnicodeDecodeError):
                continue
            recognized = _recognized_asset_literals(tree)
            replacements: list[tuple[int, int, str]] = []
            for node in ast.walk(tree):
                if not isinstance(node, ast.Constant) or not isinstance(
                    node.value,
                    str,
                ):
                    continue
                replacement = _renamed_path(
                    node.value,
                    old_path,
                    new_path,
                )
                if replacement is None:
                    continue
                if id(node) not in recognized:
                    ambiguous.append(
                        f"{path.relative_to(root).as_posix()}:"
                        f"{node.lineno}"
                    )
                    continue
                start, end = _node_text_range(text, node)
                replacements.append(
                    (start, end, ascii(replacement))
                )
            if not replacements:
                continue
            updated = text
            for start, end, replacement in sorted(
                replacements,
                reverse=True,
            ):
                updated = updated[:start] + replacement + updated[end:]
            after = updated.encode(encoding)
            _replace_bytes(path, after)
            rewrites.append(
                AssetReferenceRewrite(
                    path,
                    before,
                    after,
                    len(replacements),
                )
            )
    except Exception:
        for rewrite in reversed(rewrites):
            _replace_bytes(rewrite.path, rewrite.before)
        raise
    return PythonAssetReferenceResult(
        tuple(rewrites),
        tuple(ambiguous),
    )


def rewrite_python_module_references(
    asset_root: Path,
    old_module: str,
    new_module: str,
) -> tuple[AssetReferenceRewrite, ...]:
    """Rewrite absolute imports that refer to a moved project module."""
    root = asset_root.resolve()
    rewrites: list[AssetReferenceRewrite] = []
    try:
        for path in _python_files(root):
            try:
                before = path.read_bytes()
                encoding, _ = tokenize.detect_encoding(
                    BytesIO(before).readline
                )
                text = before.decode(encoding)
                tree = ast.parse(text, filename=str(path))
            except (OSError, SyntaxError, UnicodeDecodeError):
                continue
            replacements: list[tuple[int, int, str]] = []
            for node in ast.walk(tree):
                replacement = _renamed_import(
                    node,
                    old_module,
                    new_module,
                )
                if replacement is None:
                    continue
                start, end = _node_text_range(text, node)
                replacements.append((start, end, replacement))
            if not replacements:
                continue
            updated = text
            for start, end, replacement in sorted(
                replacements,
                reverse=True,
            ):
                updated = updated[:start] + replacement + updated[end:]
            after = updated.encode(encoding)
            _replace_bytes(path, after)
            rewrites.append(
                AssetReferenceRewrite(
                    path,
                    before,
                    after,
                    len(replacements),
                )
            )
    except Exception:
        for rewrite in reversed(rewrites):
            _replace_bytes(rewrite.path, rewrite.before)
        raise
    return tuple(rewrites)


def find_asset_references(
    asset_root: Path,
    target: Path,
    *,
    document: SceneDocument | None = None,
    document_path: Path | None = None,
    project: ProjectConfig | None = None,
) -> tuple[str, ...]:
    """Describe every reference to ``target`` (a file or folder).

    The open ``document`` is inspected in memory (it may be unsaved) and
    takes the place of ``document_path`` on disk. Every other JSON file
    below ``asset_root`` (scenes, prefabs, the project manifest, ...) is
    scanned for string values naming the target or anything inside it.
    """
    root = asset_root.resolve()
    target = target.resolve()
    relative = target.relative_to(root).as_posix()
    open_path = document_path.resolve() if document_path else None
    references: list[str] = []
    if document is not None:
        label = (
            f"{open_path.relative_to(root).as_posix()} (open scene)"
            if open_path is not None and open_path.is_relative_to(root)
            else "Open scene"
        )
        references.extend(
            f"{label}: {location}"
            for location in _document_references(document, relative)
        )
    for path in _json_files(root):
        if path == open_path or path.is_relative_to(target):
            continue
        try:
            if path.stat().st_size > _MAX_SCANNED_FILE_SIZE:
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        count = sum(1 for _ in _matching_strings(data, relative))
        if count:
            plural = "s" if count != 1 else ""
            references.append(
                f"{path.relative_to(root).as_posix()} "
                f"({count} reference{plural})"
            )
    if project is not None:
        for module in project.script_modules:
            base = project.root.joinpath(*module.split("."))
            sources = (base.with_suffix(".py"), base / "__init__.py")
            if any(
                source.exists()
                and (
                    source.resolve() == target
                    or source.resolve().is_relative_to(target)
                )
                for source in sources
            ):
                references.append(
                    f"{project.path.name}: registered script {module}"
                )
    return tuple(references)


def _document_references(
    document: SceneDocument,
    relative: str,
) -> Iterator[str]:
    for layer in document.layers:
        layer_name = str(layer.get("name") or "Layer")
        for tileset in _list(layer.get("tilesets")):
            if isinstance(tileset, dict) and _count(tileset, relative):
                name = str(tileset.get("name") or "Tileset")
                yield f"{layer_name} > tileset {name}"
        for record in _list(layer.get("objects")):
            if isinstance(record, dict):
                yield from _record_references(record, relative)
        others = {
            key: value
            for key, value in layer.items()
            if key not in {"objects", "tilesets"}
        }
        if _count(others, relative):
            yield f"layer {layer_name}"
    for view in document.ui_views:
        if _count(view, relative):
            yield f"UI view {view.get('name') or 'View'}"
    if _count(document.settings, relative):
        yield "scene settings"


def _record_references(
    record: dict[str, JsonValue],
    relative: str,
) -> Iterator[str]:
    own = {key: value for key, value in record.items() if key != "children"}
    if _count(own, relative):
        yield str(record.get("name") or record.get("type") or "Object")
    for child in _list(record.get("children")):
        if isinstance(child, dict):
            yield from _record_references(child, relative)


def _json_files(root: Path) -> Iterator[Path]:
    for current, directory_names, file_names in os.walk(root):
        directory_names[:] = [
            name for name in directory_names if not name.startswith(".")
        ]
        for name in file_names:
            if name.endswith(".json") and not name.startswith("."):
                yield (Path(current) / name).resolve()


def _python_files(root: Path) -> Iterator[Path]:
    for current, directory_names, file_names in os.walk(root):
        directory_names[:] = [
            name for name in directory_names if not name.startswith(".")
        ]
        for name in file_names:
            if name.endswith(".py") and not name.startswith("."):
                yield (Path(current) / name).resolve()


def _recognized_asset_literals(tree: ast.AST) -> set[int]:
    recognized: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(
            node.func,
            ast.Attribute,
        ):
            continue
        if node.func.attr in _RESOURCE_LOAD_METHODS and node.args:
            argument = node.args[0]
            if isinstance(argument, ast.Constant) and isinstance(
                argument.value,
                str,
            ):
                recognized.add(id(argument))
        if node.func.attr != "bundle":
            continue
        for keyword in node.keywords:
            if keyword.arg not in _RESOURCE_BUNDLE_KEYWORDS:
                continue
            recognized.update(
                id(child)
                for child in _bundle_path_literals(keyword.value)
            )
    return recognized


def _bundle_path_literals(value: ast.AST) -> Iterator[ast.Constant]:
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        yield value
    elif isinstance(value, ast.Dict):
        for child in value.values:
            yield from _bundle_path_literals(child)
    elif isinstance(value, (ast.List, ast.Set, ast.Tuple)):
        for child in value.elts:
            yield from _bundle_path_literals(child)


def _renamed_import(
    node: ast.AST,
    old_module: str,
    new_module: str,
) -> str | None:
    if isinstance(node, ast.Import):
        changed = False
        aliases: list[str] = []
        for alias in node.names:
            renamed = _renamed_module_name(
                alias.name,
                old_module,
                new_module,
            )
            changed |= renamed != alias.name
            local_name = alias.asname
            if (
                local_name is None
                and renamed != alias.name
                and renamed.split(".")[0] != alias.name.split(".")[0]
            ):
                local_name = alias.name.split(".")[0]
            aliases.append(
                renamed
                + (f" as {local_name}" if local_name is not None else "")
            )
        return f"import {', '.join(aliases)}" if changed else None
    if (
        isinstance(node, ast.ImportFrom)
        and node.level == 0
        and node.module is not None
    ):
        renamed = _renamed_module_name(
            node.module,
            old_module,
            new_module,
        )
        if renamed == node.module:
            return None
        aliases = ", ".join(
            alias.name
            + (f" as {alias.asname}" if alias.asname is not None else "")
            for alias in node.names
        )
        return f"from {renamed} import {aliases}"
    return None


def _renamed_module_name(
    module: str,
    old_module: str,
    new_module: str,
) -> str:
    if module == old_module:
        return new_module
    prefix = f"{old_module}."
    if module.startswith(prefix):
        return f"{new_module}.{module[len(prefix):]}"
    return module


def _node_text_range(
    source: str,
    node: ast.AST,
) -> tuple[int, int]:
    if (
        not hasattr(node, "lineno")
        or not hasattr(node, "col_offset")
        or node.end_lineno is None
        or node.end_col_offset is None
    ):
        raise ValueError("Python asset literal has no source range")
    lines = source.splitlines(keepends=True)
    start_line = lines[node.lineno - 1]
    end_line = lines[node.end_lineno - 1]
    start_character = len(
        start_line.encode("utf-8")[: node.col_offset].decode("utf-8")
    )
    end_character = len(
        end_line.encode("utf-8")[: node.end_col_offset].decode("utf-8")
    )
    start = sum(len(line) for line in lines[: node.lineno - 1])
    end = sum(len(line) for line in lines[: node.end_lineno - 1])
    return (
        start + start_character,
        end + end_character,
    )


def _list(value: object) -> Sequence[object]:
    return value if isinstance(value, list) else ()


def _count(value: object, relative: str) -> int:
    return sum(1 for _ in _matching_strings(value, relative))


def _matching_strings(value: object, relative: str) -> Iterator[str]:
    if isinstance(value, str):
        normalized = value.replace("\\", "/").removeprefix("./")
        if normalized == relative or normalized.startswith(relative + "/"):
            yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _matching_strings(item, relative)
    elif isinstance(value, list):
        for item in value:
            yield from _matching_strings(item, relative)


def _rewrite_references(
    value: object,
    old_path: str,
    new_path: str,
) -> int:
    count = 0
    if isinstance(value, dict):
        for key, current in value.items():
            replacement = _renamed_path(current, old_path, new_path)
            if replacement is not None:
                value[key] = replacement
                count += 1
            else:
                count += _rewrite_references(current, old_path, new_path)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            replacement = _renamed_path(item, old_path, new_path)
            if replacement is not None:
                value[index] = replacement
                count += 1
            else:
                count += _rewrite_references(item, old_path, new_path)
    return count


def _renamed_path(
    value: object,
    old_path: str,
    new_path: str,
) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.replace("\\", "/").removeprefix("./")
    if normalized == old_path:
        return new_path
    prefix = f"{old_path}/"
    if normalized.startswith(prefix):
        return f"{new_path}/{normalized[len(prefix):]}"
    return None


def _replace_bytes(path: Path, content: bytes) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        temporary.write_bytes(content)
        temporary.replace(path)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
