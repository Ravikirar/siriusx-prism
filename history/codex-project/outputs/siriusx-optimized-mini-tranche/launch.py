"""Minimal parent entry; child preloads only fixed internal code before READY."""
if __name__ == '__mp_main__':
    from mini_worker import transform as _fixed_transform
    assert _fixed_transform.__module__ == 'mini_worker'

if __name__ == '__main__':
    from mini_run import main
    raise SystemExit(main())
