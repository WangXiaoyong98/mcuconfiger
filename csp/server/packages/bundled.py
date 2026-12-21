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
# @file        bundled.py
#
# Packages shipped inside the installer (resources/packages/*.csppack) are
# installed into the user's package repository when the server starts, so a
# fresh installation can generate code without a manual package import.
# Each archive is installed once per content hash: a newer application
# version with a newer archive updates the package, a package the user
# uninstalled on purpose is not forced back.
#

from __future__ import annotations

import json
from pathlib import Path

from loguru import logger
from packages.package import Package
from utils.io import IoUtils
from utils.sys import SysUtils

STATE_FILE = "bundled.json"


def bundled_folder() -> Path:
    return Path(SysUtils.resource_folder()) / "packages"


def _state_path() -> Path:
    return Path(SysUtils.packages_folder()) / STATE_FILE


def _load_state() -> dict[str, str]:
    try:
        with open(_state_path(), encoding="utf-8") as fp:
            data = json.load(fp)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def install_bundled_packages(folder: Path | None = None) -> list[str]:
    """Install new or changed bundled archives; returns '<name>-<version>' of each installed package."""
    folder = bundled_folder() if folder is None else Path(folder)
    if not folder.is_dir():
        return []
    state = _load_state()
    installed: list[str] = []
    for archive in sorted(folder.glob("*.csppack")):
        digest = IoUtils.sha1(archive)
        if state.get(archive.name) == digest:
            continue
        logger.info(f"installing bundled package {archive.name}")
        description = Package().install(str(archive))
        if description is None:
            logger.error(f"failed to install bundled package {archive}")
            continue
        state[archive.name] = digest
        installed.append(f"{description.name}-{description.version}")
    if installed:
        _state_path().parent.mkdir(parents=True, exist_ok=True)
        with open(_state_path(), "w", encoding="utf-8") as fp:
            json.dump(state, fp, indent=2)
    return installed
