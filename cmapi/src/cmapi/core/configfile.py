"""The one reader of cmapi's own configuration files, and ConfigError, the error that stops the start (#781).

YAML 1.2.2, 3.2.1.1, defines a mapping as an unordered set of key/value node pairs "with the restriction that each of the
keys is unique" (https://yaml.org/spec/1.2.2/#3211-nodes, read 2026-12-01). PyYAML 6.0.2 does not check it: its
`construct_mapping` runs `mapping[key] = value` for each pair, so of a key written twice the last value stays and nothing is
said (https://github.com/yaml/pyyaml/blob/6.0.2/lib/yaml/constructor.py#L132-L145, read 2026-12-01). Read that way, an
approval policy that writes `enabled` twice, `false` first, loads as enabled, and a role that writes `permissions` twice
keeps only the second list. #264's review found it in clusters.yaml; #781 moved the check here, for every config file.

Every file of cmapi's configuration is read with `read_config` or `parse_config`: instance.yaml and each file that
load_instance builds (core/config.py), clusters.yaml (core/registry.py, through `document`), the optional files of
build_context (core/context.py) and each file module's own `load`. Kubernetes objects are not configuration and are not read
here: a namespace folder and a rendered manifest are read by core/kube_yaml.py, the policy bundle by core/policybundle.py.

This module imports PyYAML alone. core/config.py imports the module of every file, and each of them reads through this one,
so ConfigError lives here and core/config.py re-exports it.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import yaml

_MERGE = "tag:yaml.org,2002:merge"
# PyYAML's messages that end with a name it took from the file: an alias, a tag or a tag handle. A value written without
# quotes that starts with * or ! is read as one (YAML 1.2.2, 5.3: "*" denotes an alias node, "!" a node tag), so the name
# can be a password: `password: *hunter2` gave "found undefined alias 'hunter2'". Only these words of them are shown.
_NAMES_FILE_TEXT = ("found undefined alias", "found undefined tag handle", "could not determine a constructor for the tag")


class ConfigError(ValueError):
    """An instance configuration that cmapi cannot run with: each problem names its file. At the start it stops cmapi."""

    def __init__(self, problems: list[str]):
        super().__init__("invalid instance configuration:\n  " + "\n  ".join(problems))
        self.problems = problems


class _ConfigLoader(yaml.SafeLoader):
    """SafeLoader whose value that a standard tag cannot build fails as a YAMLError at that value's line.

    SafeConstructor builds a scalar with Python's own types, which raise their own errors: a plain 2026-13-45 raises
    ValueError from datetime.date, `!!bool maybe` KeyError, `!!int ''` IndexError (PyYAML 6.0.2, lib/yaml/constructor.py).
    They carry no line, and a KeyError's text is the value itself. core/kube_yaml.py's reader of manifests does the same
    (#680)."""

    def construct_object(self, node: yaml.Node, deep: bool = False) -> Any:
        try:
            return super().construct_object(node, deep=deep)
        except yaml.YAMLError:
            raise
        except (ValueError, TypeError, LookupError, AttributeError):
            # The tag's short name and the node's place only: never the value, which is the file's text. `from None`: a
            # traceback prints each chained error, and the KeyError's text is the value.
            raise yaml.constructor.ConstructorError(None, None, f"a value that is not a valid {node.tag.rsplit(':', 1)[-1]}",
                                                    node.start_mark) from None


def _twice_written_keys(node: yaml.Node | None, done: set[int], keys: _ConfigLoader) -> Iterator[str]:
    """Each key that a mapping of the file writes twice, with its line.

    This reads the nodes that `yaml.compose` returns, where each mapping still holds the pairs as the file writes them. A
    key that a merge (`<<: *base`) brings and the mapping writes again is therefore not a duplicate, and still overrides;
    and a second `<<` is not one either, since SafeLoader applies every merge of a mapping.

    Two keys are one key when the loaded mapping would keep only one of them: their values as SafeLoader builds them (with
    `keys`) are equal. So a quoted "dev" and a plain dev are one key, and so are 1 and 01, as they are one entry of the dict
    that `safe_load` returns."""
    if node is None or id(node) in done:       # an alias (`*base`) is the node of its anchor: read once
        return
    done.add(id(node))
    if isinstance(node, yaml.MappingNode):
        seen: set[Any] = set()
        for key, value in node.value:
            if isinstance(key, yaml.ScalarNode) and key.tag != _MERGE:
                built = keys.construct_object(key)
                if built in seen:
                    yield f"line {key.start_mark.line + 1}: the key {key.value!r} is written twice in one mapping"
                seen.add(built)
            yield from _twice_written_keys(value, done, keys)
    elif isinstance(node, yaml.SequenceNode):
        for item in node.value:
            yield from _twice_written_keys(item, done, keys)


def document(text: str, name: str) -> tuple[Any, list[str]]:
    """The content of the config file `name` and each key it writes twice ("line N: the key 'k' is written twice in one
    mapping"), for a loader that names them with the file's other problems (clusters.yaml). A text that is not YAML, or
    that holds a value its tag cannot build (a date such as 2026-13-45), is a ConfigError that names the file and the line,
    instead of PyYAML's own error.

    The ConfigError is raised `from None`. PyYAML's error prints the line of the file where it stopped (yaml/error.py,
    Mark.__str__), and nothing catches a ConfigError at the start, so Python would print that line, with the values next to
    the mistake, into the pod's log as the cause of the ConfigError."""
    try:
        # The load first: the walk then builds only the keys of a file that SafeLoader could load.
        content = yaml.load(text, Loader=_ConfigLoader)
        return content, list(_twice_written_keys(yaml.compose(text, Loader=yaml.SafeLoader), set(), _ConfigLoader("")))
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f"line {mark.line + 1}: " if mark else ""
        why = str(getattr(exc, "problem", None) or exc)
        why = next((words for words in _NAMES_FILE_TEXT if why.startswith(words)), why)
        raise ConfigError([f"{name}: {where}not YAML that can be read: {why}"]) from None
    except ValueError:
        # No YAMLError and no line: PyYAML's scanner builds a \U escape with chr(), which refuses a number above 10FFFF.
        raise ConfigError([f"{name}: not YAML that can be read: an escape such as \\U00110000 that is no character"]) from None
    except RecursionError:
        # PyYAML's composer recurses once for each level of nesting, and so does the walk above.
        raise ConfigError([f"{name}: not YAML that can be read: nested deeper than cmapi reads"]) from None


def parse_config(text: str, name: str) -> Any:
    """The content of the config file `name`, from its text. A key written twice in one mapping, or a text that is not
    YAML, is a ConfigError that names the file and each line."""
    content, twice = document(text, name)
    if twice:
        raise ConfigError([f"{name}: {problem}" for problem in twice])
    return content


def read_text(path: str | Path, name: str) -> str:
    """The text of the config file at `path`. YAML is UTF-8 text here (YAML 1.2.2, 5.2: a processor "must support the UTF-8
    and UTF-16 character encodings", and UTF-8 is the default), read as such whatever the process's locale is. A file in
    another encoding, such as one saved as Latin-1 with an accented letter in a comment, is a ConfigError that names the file
    and the line, instead of a UnicodeDecodeError that names neither."""
    try:
        return Path(path).read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        line = exc.object[:exc.start].count(b"\n") + 1
        raise ConfigError([f"{name}: line {line}: not UTF-8 text"]) from None


def read_config(path: str | Path, name: str | None = None) -> Any:
    """The content of the config file at `path`, named `name` in each problem (the file's own name when not given)."""
    name = name or Path(path).name
    return parse_config(read_text(path, name), name)
