#!/usr/bin/env python3
# -*- coding:utf-8 -*-

# Licensed under the Apache License v. 2 (the "License")
# You may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0.html
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# Copyright (C) 2025-2025 xqyjlj<xqyjlj@126.com>
#
# @author      xqyjlj
# @file        generator_loader.py
#
# Change Logs:
# Date           Author       Notes
# ------------   ----------   -----------------------------------------------
# 2025-07-07     xqyjlj       initial version
# 2026-12-18     csplink      load filters as plain modules, reload on any change
#

import importlib
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Dict, Optional

from loguru import logger
from utils.io import IO_UTILS


class GeneratorLoader:
    """Import a HAL generator package (tools/generator) under a unique name.

    Layout::

        <name>            -> tools/generator/generator.py (package, __path__ = tools/generator)
        <name>.filters    -> tools/generator/filters      (namespace package)
        <name>.filters.x  -> tools/generator/filters/x.py (plain modules)
        <name>.<other>    -> any other sub package (e.g. chipdata)

    Filter modules are plain modules, so ``from .common import ...`` and
    ``from ..chipdata import ...`` resolve normally and every module exists
    once (one ConfigError class, one registry). When any .py file of the
    generator changes, the whole package is dropped and imported again.
    """

    def __init__(self, name: str, folder: Path):
        self._package_name = name
        self._folder = folder
        self._filters_folder = self._folder / "filters"
        self._filters_package_name = f"{name}.filters"
        self._file_sha1_cache: Dict[str, str] = {}

    def load(self) -> Optional[ModuleType]:
        if self._sources_changed():
            self._purge()
        self._create_packages()
        self._load_filters()
        return self._load_generator()

    def _sources_changed(self) -> bool:
        changed = False
        for file in sorted(self._folder.rglob("*.py")):
            if self._is_file_changed(file):
                changed = True
        return changed

    def _purge(self) -> None:
        prefix = self._package_name + "."
        for name in list(sys.modules):
            if name == self._package_name or name.startswith(prefix):
                del sys.modules[name]

    def _create_packages(self) -> None:
        if self._package_name not in sys.modules:
            pkg = ModuleType(self._package_name)
            pkg.__path__ = [str(self._folder)]
            sys.modules[self._package_name] = pkg

        if self._filters_package_name not in sys.modules:
            filters_pkg = ModuleType(self._filters_package_name)
            filters_pkg.__path__ = [str(self._filters_folder)]
            sys.modules[self._filters_package_name] = filters_pkg

    def _load_filters(self) -> None:
        if not self._filters_folder.exists():
            return
        for file in sorted(self._filters_folder.glob("*.py")):
            full_name = f"{self._filters_package_name}.{file.stem}"
            if full_name in sys.modules:
                continue  # already imported (possibly by another filter)
            try:
                importlib.import_module(full_name)
            except Exception as e:
                logger.warning(f"Failed to load filter {file}: {e}")

    def _load_generator(self) -> Optional[ModuleType]:
        gen_file = self._folder / "generator.py"
        if not gen_file.exists():
            return None

        module = sys.modules.get(self._package_name)
        if module is not None and hasattr(module, "files_table"):
            return module

        try:
            return self._load_module(self._package_name, gen_file, [str(self._folder)])
        except Exception as e:
            logger.error(f"Failed to load generator: {e}")
            return None

    def _load_module(
        self, name: str, file: Path, search_paths: list | None
    ) -> ModuleType:
        spec = importlib.util.spec_from_file_location(
            name, file, submodule_search_locations=search_paths
        )
        if spec is None or spec.loader is None:
            raise ImportError(f"Could not create spec for {file}")

        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
        except Exception:
            del sys.modules[name]
            raise
        return module

    def _is_file_changed(self, file_path: Path) -> bool:
        file_key = str(file_path.absolute())
        current_sha1 = IO_UTILS.sha1(file_path)

        if file_key not in self._file_sha1_cache:
            self._file_sha1_cache[file_key] = current_sha1
            return True

        if self._file_sha1_cache[file_key] != current_sha1:
            self._file_sha1_cache[file_key] = current_sha1
            return True

        return False

    @property
    def filters_package_name(self) -> str:
        return self._filters_package_name
