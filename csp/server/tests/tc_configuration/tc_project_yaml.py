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
# @file        tc_project_yaml.py
# @brief       project files are read with the YAML 1.2 core rules of the app that wrote them

from __future__ import annotations

import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from ruamel.yaml import YAML

from utils.project import ProjectUtils

from . import sp28038_harness as h

# what the `yaml` npm package writes: 4_0 and 0b01 are plain strings in YAML 1.2 core
APP_YAML = """\
group: 4_0
binary: 0b01
separated: 1_000
quoted: '3_1'
int: 12
negative: -3
hex: 0x1F
octal: 0o17
float: 1.5
exp: 1e3
flag: true
none: null
"""


class ProjectYamlTests(unittest.TestCase):
    def test_app_written_scalars(self):
        loaded = ProjectUtils.yaml().load(APP_YAML)
        self.assertEqual(
            {key: loaded[key] for key in ("group", "binary", "separated", "quoted")},
            {"group": "4_0", "binary": "0b01", "separated": "1_000", "quoted": "3_1"},
        )
        self.assertEqual(
            [
                loaded[key]
                for key in ("int", "negative", "hex", "octal", "float", "exp")
            ],
            [12, -3, 31, 15, 1.5, 1000.0],
        )
        self.assertIs(loaded["flag"], True)
        self.assertIsNone(loaded["none"])

    def test_saved_priority_group_generates(self):
        tmp = Path(tempfile.mkdtemp(prefix="csp_yaml_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        data = h.project_data("yamlgroup", configs={"NVIC": {"priority_group": "3_1"}})
        buffer = io.StringIO()
        YAML().dump(data, buffer)
        # ruamel quotes the value; the app's writer leaves it plain
        text = buffer.getvalue().replace("'3_1'", "3_1")
        self.assertIn("priority_group: 3_1\n", text)
        loaded = json.loads(json.dumps(ProjectUtils.yaml().load(text)))
        self.assertEqual(loaded["configs"]["NVIC"]["priority_group"], "3_1")
        h.generate(loaded, tmp)
        self.assertEqual(h.core_errors(tmp), [])


if __name__ == "__main__":
    unittest.main()
