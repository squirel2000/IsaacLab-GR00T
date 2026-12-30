"""Local entry with the command line of the first version: python run.py <raw_0.mcap> <manifest.json> [--scenario NAME]"""
from curation.run import main

if __name__ == "__main__":
    raise SystemExit(main())
