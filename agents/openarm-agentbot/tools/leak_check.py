"""Check deployable skill surfaces for ground-truth references."""
import argparse

from openarm_agent.registry import leak_check


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update-baseline", action="store_true")
    args = parser.parse_args()
    findings = leak_check.scan()
    baseline = leak_check.load_baseline()
    new, errors, count = leak_check.compare(findings, baseline)
    for finding in new:
        print(leak_check.describe(finding))
    print(f"Baselined findings: {count}")
    if args.update_baseline:
        leak_check.update_baseline(findings, baseline)
        _, errors, _ = leak_check.compare(findings, leak_check.load_baseline())
    for error in errors:
        print(error)
    return bool(new or errors)


if __name__ == "__main__":
    raise SystemExit(main())
