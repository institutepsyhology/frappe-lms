"""Run on the server in the bench sites directory. JSON input is read only from stdin."""

import argparse
import importlib.util
import json
from pathlib import Path
import sys

import frappe


def load(name, path, cert=None):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    if cert:
        module.cert = cert
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["check", "apply", "live", "verify"])
    args = parser.parse_args()
    directory = Path(__file__).resolve().parent
    if args.action in ("check", "apply"):
        cert = load("mv_certificates_stage", directory / "mv_certificates.py")
    else:
        from lms.lms import mv_certificates as cert
    frappe.init(site=cert.SITE)
    frappe.connect()
    try:
        if args.action == "verify":
            load("mv_verify", directory / "verify.py", cert).verify()
        else:
            load("mv_import", directory / "migrate.py", cert).run(json.load(sys.stdin), args.action)
    finally:
        frappe.db.rollback()
        frappe.destroy()


if __name__ == "__main__":
    main()
