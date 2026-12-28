import argparse


class CommandLine(argparse.ArgumentParser):
    """argparse, except that a mistyped command raises ValueError, so it reaches the
    user as a JSON error like every other problem."""

    def __init__(self, script_name, usage, files="files"):
        super().__init__(prog=script_name, usage=usage, add_help=False, allow_abbrev=False)
        self.add_argument(files, nargs="*")

    def error(self, message):
        raise ValueError(f"{message[0].upper()}{message[1:]}. Usage: python {self.prog} {self.usage}")
