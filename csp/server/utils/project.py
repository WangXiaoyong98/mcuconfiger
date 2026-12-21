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
# @file        project.py
#
# Change Logs:
# Date           Author       Notes
# ------------   ----------   -----------------------------------------------
# 2025-07-07     xqyjlj       initial version
#

import os
import re

import jsonschema
from loguru import logger
from packages.package import Package
from public.csp.project import Project
from ruamel.yaml import YAML
from ruamel.yaml.nodes import ScalarNode
from ruamel.yaml.resolver import VersionedResolver

from .sys import SysUtils

# YAML 1.2 core schema numbers, as understood by the `yaml` npm package that writes .csp files
_CORE_NUMBER = re.compile(
    r"^(?:[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+"
    r"|[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?"
    r"|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$"
)
_NUMBER_TAGS = ("tag:yaml.org,2002:int", "tag:yaml.org,2002:float")


class _CoreSchemaResolver(VersionedResolver):
    """Resolve plain scalars like the application that wrote the project file.

    The app saves projects with the `yaml` npm package (YAML 1.2 core schema), which leaves
    values such as the NVIC priority group ``4_0`` or ``0b01`` unquoted because they are
    strings there. ruamel.yaml also accepts ``_`` digit separators and ``0b`` binaries and
    would load them as the numbers 40 and 1.
    """

    def resolve(self, kind, value, implicit):
        tag = super().resolve(kind, value, implicit)
        if (
            kind is ScalarNode
            and implicit[0]
            and str(tag) in _NUMBER_TAGS
            and not _CORE_NUMBER.match(value)
        ):
            return self.DEFAULT_SCALAR_TAG
        return tag


class ProjectUtils:
    def __init__(self):
        pass

    @staticmethod
    def yaml() -> YAML:
        """YAML loader for project (.csp) files, see _CoreSchemaResolver."""
        yaml = YAML()
        yaml.Resolver = _CoreSchemaResolver
        return yaml

    @staticmethod
    @logger.catch(default=False)
    def check_project(project: dict) -> bool:
        with open(
            os.path.join(SysUtils.database_folder(), "schema", "project.yml"),
            "r",
            encoding="utf-8",
        ) as f:
            yaml = YAML()
            schema = yaml.load(f.read())
            jsonschema.validate(instance=project, schema=schema)
        return True

    @staticmethod
    @logger.catch(default=Project({}))
    def load_project_from_file(file: str) -> Project:
        if os.path.isfile(file):
            with open(file, "r", encoding="utf-8") as f:
                project = ProjectUtils.yaml().load(f.read())
                return ProjectUtils.load_project(project, file)
        else:
            logger.error(f"{file} is not file!")
            return Project({})

    @staticmethod
    @logger.catch(default=Project({}))
    def load_project(project: dict, file: str) -> Project:
        yaml = YAML()
        succeed = ProjectUtils.check_project(project)
        if succeed:
            p = Project(project)
            index = Package().index()
            
            # 如果halVersion为空字符串，尝试使用"latest"版本号
            hal_version = p.gen.halVersion
            if not hal_version:
                hal_versions = index.versions("hal", p.gen.hal)
                if hal_versions:
                    # 尝试使用"latest"版本，如果不存在则使用第一个版本
                    if "latest" in hal_versions:
                        hal_version = "latest"
                    else:
                        hal_version = hal_versions[0]
            
            hal_folder = index.path("hal", p.gen.hal, hal_version)
            
            # 如果toolchainsVersion为空字符串，尝试使用"latest"版本号
            toolchains_version = p.gen.toolchainsVersion
            if not toolchains_version:
                toolchains_versions = index.versions("toolchains", p.gen.toolchains)
                if toolchains_versions:
                    # 尝试使用"latest"版本，如果不存在则使用第一个版本
                    if "latest" in toolchains_versions:
                        toolchains_version = "latest"
                    else:
                        toolchains_version = toolchains_versions[0]
            
            toolchains_folder = index.path(
                "toolchains", p.gen.toolchains, toolchains_version
            )
            
            user_data = {
                "hal_folder": hal_folder,
                "toolchains_folder": toolchains_folder,
                "path": file,
            }
            return Project(project, user_data)
        else:
            return Project({})

    @staticmethod
    def check_generate_setting_valid(project: Project) -> tuple[bool, str]:
        if project.gen.useToolchainsPackage and not os.path.isdir(
            project.toolchains_folder()
        ):
            if project.gen.toolchains != "default":
                return (
                    False,
                    f"the toolchains folder does not exist! maybe the toolchains '{project.gen.toolchains}:{project.gen.toolchainsVersion}' is not installed yet",
                )
        elif not os.path.isdir(project.hal_folder()):
            return (
                False,
                f"the hal folder does not exist! maybe the hal '{project.gen.hal}:{project.gen.halVersion}' is not installed yet",
            )
        elif project.gen.builder == "":
            return False, "the builder is not set"
        elif project.gen.builderVersion == "":
            return (
                False,
                f"the builder {project.gen.builder!r} version is not set",
            )

        return True, ""
