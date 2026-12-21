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
# @file        chip.py
#

from csp.project import Project

from ..chipdata import device, irq

infos = {
    "SP28038": {
        "flash": dict(device.MEMORY["flash"]),
        "ram": dict(device.MEMORY["ram"]),
        "dflash": dict(device.MEMORY["dflash"]),
        "vector_table_size": device.VECTOR_TABLE_SIZE,
        "class": "SP28038",
        "line": "SP28038",
    }
}


def chip_info(project: Project) -> dict:
    return infos[project.targetChip]


def chip_vector_table(project: Project) -> list:
    """Handler symbol for every external vector (None for reserved slots)."""
    return irq.vector_table()


def chip_core_exceptions(project: Project) -> list:
    return [name for name, _ in irq.CORE_EXCEPTIONS]


def _size(value, default: int) -> int:
    try:
        value = int(value)
    except (TypeError, ValueError):
        return default
    return default if value < 0 else value


def chip_stack_size(project: Project) -> int:
    return _size(project.gen.linker.stackSize, 0x400)


def chip_heap_size(project: Project) -> int:
    return _size(project.gen.linker.heapSize, 0x200)
