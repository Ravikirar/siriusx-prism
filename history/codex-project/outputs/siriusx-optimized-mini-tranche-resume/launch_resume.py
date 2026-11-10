"""Fixed preloaded supervised worker; operator entry has no retry loop."""
if __name__ == '__mp_main__':
    from mini_worker import transform as _fixed_transform
    assert _fixed_transform.__module__ == 'mini_worker'

if __name__ == '__main__':
    from resume_run import main
    raise SystemExit(main())
