"""Generate (and optionally compile) SP28038 projects with the real Coder.

Used by tc_sp28038_*.py and usable from the command line::

    python tests/tc_configuration/sp28038_harness.py <project.json|demo> <out_dir> [--build]

``--build`` compiles and links the generated project with arm-none-eabi-gcc
(found through $ARM_GCC_BIN or PATH), using the same source/include/define
lists the CMake/XMake generators use.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
SERVER = ROOT / "csp" / "server"
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))
if Path(sys.argv[0]).resolve().parent != SERVER:
    # SysUtils derives the resource/public folders from sys.argv[0]
    sys.argv[0] = str(SERVER / "test.py")

from ruamel.yaml import YAML  # noqa: E402

from coder.coder import Coder  # noqa: E402
from public.csp.project import Project  # noqa: E402
from public.csp.summary import Summary  # noqa: E402
from utils.sys import SYS_UTILS  # noqa: E402,F401  (adds server/public to sys.path)

HAL = ROOT / "csp_hal_sp28038"
SUMMARY_FILE = (
    ROOT / "csp" / "resources" / "database" / "summary" / "StarPower" / "SP28038.yml"
)
MCU_FLAGS = ["-mcpu=cortex-m4", "-mthumb", "-mfpu=fpv4-sp-d16", "-mfloat-abi=hard"]


def project_data(
    name: str = "demo", builder: str = "CMake", modules=None, configs=None
) -> dict:
    return {
        "name": name,
        "version": "1.0.0",
        "vendor": "StarPower",
        "targetChip": "SP28038",
        "gen": {
            "hal": "csp_hal_sp28038",
            "halVersion": "latest",
            "builder": builder,
            "builderVersion": (
                "v3.7"
                if builder == "CMake"
                else ("v2.8.1" if builder == "XMake" else "v5.41")
            ),
            "toolchains": "gcc-arm-none-eabi" if builder != "MDK-Arm" else "default",
            "toolchainsVersion": "",
            "copyLibrary": True,
            "useToolchainsPackage": False,
            "linker": {"heapSize": 0x200, "stackSize": 0x400},
        },
        "modules": list(modules or []),
        "configs": dict(configs or {}),
    }


def summary() -> Summary:
    with open(SUMMARY_FILE, encoding="utf-8") as fp:
        return Summary(YAML(typ="safe").load(fp))


def generate(data: dict, out: Path) -> Coder:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    project = Project(
        data, {"hal_folder": str(HAL), "path": str(out / f"{data['name']}.csp")}
    )
    coder = Coder(project, summary())
    coder.generate(str(out))
    return coder


def _builder_module(coder: Coder):
    return sys.modules[f"{coder._package_name}.filters.builder"]


def _gcc(tool: str) -> str:
    folder = os.environ.get("ARM_GCC_BIN")
    if folder:
        candidate = Path(folder) / (tool + (".exe" if os.name == "nt" else ""))
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(tool)
    if not found:
        raise FileNotFoundError(f"{tool} not found (set ARM_GCC_BIN)")
    return found


def have_gcc() -> bool:
    try:
        _gcc("arm-none-eabi-gcc")
        return True
    except FileNotFoundError:
        return False


def build(coder: Coder, out: Path, extra_flags: list[str] | None = None) -> Path:
    """Compile + link the generated project; returns the ELF path."""
    out = Path(out)
    builder = _builder_module(coder)
    project = coder._project
    sources = list(builder.builder_src_files(project)) + ["startup_gcc.S"]
    # vendor headers through -isystem: only warnings of the generated code matter here
    includes = [
        f"-{'isystem' if d.startswith('hal') else 'I'}{out / d}"
        for d in builder.builder_inc_dirs(project)
    ]
    defines = [f"-D{d}" for d in builder.builder_defines(project)]
    gcc = _gcc("arm-none-eabi-gcc")
    obj_dir = out / "build_test"
    obj_dir.mkdir(exist_ok=True)
    flags = MCU_FLAGS + [
        "-Og",
        "-g",
        "-ffunction-sections",
        "-fdata-sections",
        "-Wall",
        "-Werror=implicit-function-declaration",
    ]
    flags += extra_flags or []

    def compile_one(src: str) -> tuple[str, Path, subprocess.CompletedProcess]:
        obj = obj_dir / (src.replace("/", "_") + ".o")
        lang = ["-x", "assembler-with-cpp"] if src.endswith(".S") else ["-std=gnu99"]
        cmd = [
            gcc,
            *flags,
            *lang,
            *defines,
            *includes,
            "-c",
            str(out / src),
            "-o",
            str(obj),
        ]
        return (
            src,
            obj,
            subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", errors="replace"
            ),
        )

    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as pool:
        results = list(pool.map(compile_one, sources))
    errors = []
    for src, _obj, result in results:
        if result.returncode != 0:
            errors.append(f"--- {src}\n{result.stderr}")
    if errors:
        raise RuntimeError("compile failed\n" + "\n".join(errors))
    warnings = {
        src: r.stderr
        for src, _o, r in results
        if r.stderr.strip() and src.startswith("core/")
    }

    elf = obj_dir / f"{project.name}.elf"
    cmd = [
        gcc,
        *MCU_FLAGS,
        "-specs=nano.specs",
        "-specs=nosys.specs",
        "-Wl,--gc-sections",
        "-Wl,--no-warn-rwx-segments",
        f"-T{out / builder.builder_linker_script(project)}",
        f"-Wl,-Map={obj_dir / 'out.map'}",
        *[str(o) for _s, o, _r in results],
        "-lm",
        "-o",
        str(elf),
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if result.returncode != 0:
        raise RuntimeError("link failed\n" + result.stderr)
    build.warnings = warnings  # type: ignore[attr-defined]
    build.link_output = result.stderr  # type: ignore[attr-defined]
    return elf


def symbols(elf: Path) -> dict[str, int]:
    nm = _gcc("arm-none-eabi-nm")
    result = subprocess.run(
        [nm, str(elf)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    table = {}
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) == 3:
            table[parts[2]] = int(parts[0], 16)
    return table


def symbol_types(obj: Path) -> dict[str, str]:
    """nm symbol type letters (T = global function, W = weak, U = undefined) of a file."""
    nm = _gcc("arm-none-eabi-nm")
    result = subprocess.run(
        [nm, str(obj)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return {
        parts[-1]: parts[-2]
        for parts in (line.split() for line in result.stdout.splitlines())
        if len(parts) >= 2
    }


def core_errors(out: Path) -> list[str]:
    """``#error`` lines of every generated core/ file."""
    lines = []
    for path in sorted((Path(out) / "core").rglob("*.[ch]")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("#error"):
                lines.append(f"{path.name}: {line}")
    return lines


def main(argv: list[str]) -> int:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("project", help="project json file or 'demo'")
    parser.add_argument("out")
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args(argv)
    if args.project == "demo":
        data = project_data()
    else:
        with open(args.project, encoding="utf-8") as fp:
            data = json.load(fp)
    coder = generate(data, Path(args.out))
    print(
        "generated",
        len([f for f, i in coder.files_table.items() if i.get("gen", True)]),
        "files",
    )
    for line in core_errors(Path(args.out)):
        print("error:", line)
    if args.build:
        elf = build(coder, Path(args.out))
        for src, text in build.warnings.items():  # type: ignore[attr-defined]
            print(f"warnings in {src}:\n{text}")
        print("linked", elf)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
