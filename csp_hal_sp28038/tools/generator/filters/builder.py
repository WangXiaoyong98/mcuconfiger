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
# @file        builder.py
#
# Source/include lists shared by the CMake, XMake and MDK generators.
#

from csp.project import Project

from ..chipdata import device
from . import chip
from .common import generated_modules

inc_dirs = [
    "core/inc",
    "hal/libraries/cmsis/device",
    "hal/libraries/cmsis/inc",
    "hal/libraries/std_drivers",
    "hal/libraries/std_drivers/inc",
    "hal/libraries/std_drivers/src",
    "hal/libraries/Utilities",
    "hal/libraries/Utilities/retarget",
]


def _drivers(project: Project) -> list[str]:
    drivers = set(device.BASE_DRIVERS)
    for module in generated_modules(project):
        drivers.update(module.driver)
    return sorted(drivers)


def builder_defines(project: Project) -> list[str]:
    info = chip.chip_info(project)
    defines = {info["class"], "SP28038", "CPU_SP28038"}
    return sorted(defines)


def builder_inc_dirs(project: Project) -> list[str]:
    return list(inc_dirs)


def uses_gcc(project: Project) -> bool:
    """GNU toolchain projects: linker script, startup_gcc.S and csp_syscalls.c."""
    return project.gen.builder in ("CMake", "XMake") or project.gen.toolchains == "gcc-arm-none-eabi"


def builder_src_files_group(project: Project) -> dict[str, list[str]]:
    core = ["core/src/csp_main.c"] + [f"core/src/csp_{m.file}.c" for m in generated_modules(project)]
    if uses_gcc(project):
        core.append("core/src/csp_syscalls.c")
    group = {
        "core": sorted(core),
        "cmsis": ["core/src/csp_system_sp28038.c"],
        "std_drivers": [f"hal/libraries/std_drivers/src/{name}" for name in _drivers(project)],
    }
    if project.gen.builder == "MDK-Arm":
        group["startup"] = ["startup_arm.s"]
    return group


def builder_src_files(project: Project) -> list[str]:
    files: set[str] = set()
    for _, value in builder_src_files_group(project).items():
        files.update(value)
    return sorted(files)


def builder_linker_script(project: Project) -> str:
    return f"{project.targetChip}.lds"
