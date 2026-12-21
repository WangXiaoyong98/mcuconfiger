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
# @file        bundle_packages.py
#
# Packs package source folders (default: ../csp_hal_sp28038) into
# resources/packages/, which the installer ships and the server installs on
# first start (see server/packages/bundled.py).
#
#   python tools/bundle_packages.py [package folder ...]
#

import sys
from pathlib import Path

CSP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CSP / "server"))

from packages.package import Package  # noqa: E402

DEFAULT_PACKAGES = [CSP.parent / "csp_hal_sp28038"]


def main(folders: list[str]) -> int:
    output = CSP / "resources" / "packages"
    output.mkdir(parents=True, exist_ok=True)
    for old in output.glob("*.csppack"):
        old.unlink()
    for folder in [Path(f).resolve() for f in folders] or DEFAULT_PACKAGES:
        package = Package()
        description = package.get_package_description(str(folder))
        if description is None:
            print(f"error: {folder} has no valid .csppdsc", file=sys.stderr)
            return 1
        archive = output / f"{description.name}-{description.version}.csppack"
        package.compress_directory(str(folder), str(archive))
        print(f"bundled {archive.relative_to(CSP)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
