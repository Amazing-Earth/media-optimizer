"""Start of the packaged program."""

import multiprocessing

from mediaopt.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
