"""PyInstaller entry point. freeze_support must run before anything else so
the optimizer's worker processes start correctly from the frozen app."""
from multiprocessing import freeze_support

if __name__ == "__main__":
    freeze_support()
    from siriusx_prism.__main__ import main
    main()
