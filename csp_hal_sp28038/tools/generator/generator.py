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
# @file        generator.py
#
# Entry points used by the CSP server (server/coder/coder.py):
#   files_table(project)               -> files to render and their templates
#   copy_library(project, out, cb)     -> copy the vendor SDK into <out>/hal
#   get_mdk(project, path)             -> data for the Keil uvprojx generator
#

import glob
import os
import shutil
import xml.etree.ElementTree as etree
from typing import Callable

from csp.project import Project

from .chipdata import device
from .filters import builder, chip
from .filters.common import generated_modules

script_dir = os.path.dirname(__file__)
root_dir = os.path.join(script_dir, "..", "..")


def files_table(project: Project) -> dict[str, dict]:
    target = project.targetChip
    files: dict[str, dict] = {
        "core/inc/csp_main.h": {"brief": "main program body"},
        "core/src/csp_main.c": {"brief": "main program body"},
        "core/src/csp_system_sp28038.c": {
            "brief": "CMSIS Cortex-M4 device system source file (SystemInit, SystemCoreClock)"
        },
        ".gitignore": {"force": False},
    }

    active = {p.name for p in generated_modules(project)}
    for p in device.PERIPHERALS:
        header = f"core/inc/csp_{p.file}.h"
        source = f"core/src/csp_{p.file}.c"
        gen = p.name in active
        files[header] = {
            "brief": f"{p.name} configuration generated from the project settings",
            "template": "csp_peripheral.h.j2",
            "module": p.name,
            "gen": gen,
        }
        files[source] = {
            "brief": f"{p.name} configuration generated from the project settings",
            "template": "csp_peripheral.c.j2",
            "module": p.name,
            "gen": gen,
        }

    build = project.gen.builder
    if build == "CMake":
        files["CMakeLists.txt"] = {"brief": "this file provides code for the cmake build system"}
    elif build == "XMake":
        files["xmake.lua"] = {"brief": "this file provides code for the xmake build system"}
    elif build == "MDK-Arm":
        files[f"{project.name}.uvprojx"] = {}
        files["startup_arm.s"] = {"brief": f"Cortex-M4 startup file for {target} (Arm Compiler)"}
        files[f"{target}_flash.sct"] = {
            "brief": f"scatter file for the {target} device (Arm Compiler)",
            "template": "scatter.sct.j2",
        }

    if builder.uses_gcc(project):
        files["core/src/csp_syscalls.c"] = {
            "brief": "C library system calls and assert() handler for GCC (weak, can be overridden)"
        }
        files[f"{target}.lds"] = {
            "brief": f"linker script for the {target} device (GNU ld)",
            "template": "linker_script.lds.j2",
        }
        files["startup_gcc.S"] = {"brief": f"Cortex-M4 startup file for {target} (GCC)"}

    return files


def copy_library(project: Project, output: str, callback: Callable[[str, int, int, bool, str], None]):
    patterns = [
        "libraries/cmsis/device/*.h",
        "libraries/cmsis/inc/*.h",
        "libraries/std_drivers/inc/*.h",
        "libraries/std_drivers/src/*.c",
        "libraries/std_drivers/src/*.h",
        "libraries/common/include/driverlib.h",
        "libraries/Utilities/*.c",
        "libraries/Utilities/*.h",
        "libraries/Utilities/retarget/*",
        "resources/debug/svd/sp28038.svd",
        "LICENSE",
    ]
    copies: dict[str, str] = {}
    for pattern in patterns:
        for source in glob.glob(f"{root_dir}/{pattern}"):
            if not os.path.isfile(source):
                continue
            rel = os.path.relpath(source, root_dir).replace("\\", "/")
            if rel == "libraries/common/include/driverlib.h":
                rel = "libraries/std_drivers/src/driverlib.h"
            copies[source] = f"{output}/hal/{rel}"

    count = len(copies)
    for index, (source, dest) in enumerate(sorted(copies.items()), start=1):
        if os.path.exists(dest):
            callback(dest, index, count, False, "because the file already exists")
            continue
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy(source, dest)
        callback(dest, index, count, True, "because the file does not exist")


def get_mdk(project: Project, path: str = ""):
    if not path or not os.path.isfile(path):
        path = f"{root_dir}/tools/generator/resource/template.uvprojx"

    tree = etree.parse(path)
    info = chip.chip_info(project)
    cpu = (
        f'IRAM(0x{info["ram"]["addr"]:08X},0x{info["ram"]["size"]:08X}) '
        f'IROM(0x{info["flash"]["addr"]:08X},0x{info["flash"]["size"]:08X}) '
        'CPUTYPE("Cortex-M4") FPU2 CLOCK(8000000) ELITTLE'
    )
    return {
        "etree": tree,
        "cpu": cpu,
        "vendor": "StarPower",
        "defines": builder.builder_defines(project),
        "includes": builder.builder_inc_dirs(project),
        "files": builder.builder_src_files_group(project),
        "line": info["line"],
        "scatter": f"{project.targetChip}_flash.sct",
        "managed_prefixes": ["core/src/csp_", "hal/", "startup_"],
    }
