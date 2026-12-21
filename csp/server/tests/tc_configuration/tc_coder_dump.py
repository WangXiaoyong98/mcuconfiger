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
# @file        tc_coder_dump.py
# @brief       the code preview marks a file as changed only when its content changes

from __future__ import annotations

import copy
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from actions.coder_dump import action_coder_dump, keep_header_time

from . import sp28038_harness as h
from .sp28038_harness import Project

CONFIGS = {
    "SCI1": {"mode": "async", "baudrate": 9600},
    "pins": {"GPIO9": {"function": "SCI1:TX"}, "GPIO16": {"function": "SCI1:RX"}},
}


class CoderDumpDiffTests(unittest.TestCase):
    def test_header_time_is_not_a_change(self):
        old = [
            "/**\n",
            " *  @time:              2025-01-01 10:00:00\n",
            " */\n",
            "int a;\n",
        ]
        new = [
            "/**\n",
            " *  @time:              2026-12-19 14:00:00\n",
            " */\n",
            "int b;\n",
        ]
        self.assertEqual(keep_header_time(old, new), [old[0], old[1], new[2], new[3]])
        lds = [";  @time:   2025-01-01 10:00:00\n"]
        self.assertEqual(
            keep_header_time(lds, [";  @time:   2026-12-19 14:00:00\n"]), lds
        )
        self.assertEqual(
            keep_header_time([], new), new, "a new file keeps its own time"
        )

    def test_only_files_with_new_content_have_a_diff(self):
        tmp = Path(tempfile.mkdtemp(prefix="csp_dump_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        data = h.project_data(
            "dumpdiff", modules=["SCI1"], configs=copy.deepcopy(CONFIGS)
        )
        h.generate(data, tmp)
        # an older generation: every header carries another time
        for file in tmp.rglob("*"):
            if (
                file.is_file()
                and "hal" not in file.relative_to(tmp).parts
                and file.suffix != ".csp"
            ):
                text = file.read_text(encoding="utf-8")
                file.write_text(
                    re.sub(r"(@time:\s*).*", r"\g<1>2000-01-01 00:00:00", text),
                    encoding="utf-8",
                    newline="",
                )

        def changed(configs: dict) -> list[str]:
            data = h.project_data("dumpdiff", modules=["SCI1"], configs=configs)
            project = Project(
                data, {"hal_folder": str(h.HAL), "path": str(tmp / "dumpdiff.csp")}
            )
            files = action_coder_dump(project, True, str(tmp), data)
            return sorted(name for name, file in files.items() if file.get("diff"))

        self.assertEqual(changed(copy.deepcopy(CONFIGS)), [])
        faster = copy.deepcopy(CONFIGS)
        faster["SCI1"]["baudrate"] = 115200
        self.assertIn("core/src/csp_sci.c", changed(faster))
        self.assertNotIn("core/src/csp_main.c", changed(faster))


if __name__ == "__main__":
    unittest.main()
