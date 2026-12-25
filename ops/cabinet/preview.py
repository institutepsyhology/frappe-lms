"""Run candidate functions in one disposable bench process without changing its files."""
from pathlib import Path


def program(files):
    imports = b"""
import sys
from types import ModuleType
from lms.lms import api, utils
import lms.lms
cabinet_statistics = ModuleType("lms.lms.cabinet_statistics")
sys.modules[cabinet_statistics.__name__] = lms.lms.cabinet_statistics = cabinet_statistics
cabinet_scripts = ModuleType("lms.lms.cabinet_scripts")
sys.modules[cabinet_scripts.__name__] = lms.lms.cabinet_scripts = cabinet_scripts
cabinet_footer = ModuleType("lms.lms.cabinet_footer")
sys.modules[cabinet_footer.__name__] = lms.lms.cabinet_footer = cabinet_footer
"""
    for name in ("cabinet_statistics", "cabinet_scripts", "cabinet_footer", "utils", "api"):
        code = files[name + ".py"]
        imports += b"exec(compile(" + repr(code).encode("ascii") + b", '" + name.encode() + b".py', 'exec'), "
        imports += name.encode() + b".__dict__)\n"
    return imports + (Path(__file__).parent / "verify_live.py").read_bytes()


if __name__ == "__main__":
    import sys
    sys.stdout.buffer.write(program({p.name: p.read_bytes() for p in Path(sys.argv[1]).glob("*.py")}))
