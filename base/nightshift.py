"""Compatibility entry point for the original Nightshift command."""

if __name__ == "__main__":
    import runpy
    runpy.run_module("green_herring", run_name="__main__")
else:
    import sys
    import green_herring
    sys.modules[__name__] = green_herring
