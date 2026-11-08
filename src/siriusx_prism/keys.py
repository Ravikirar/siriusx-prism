"""API keys live in memory, or in Windows Credential Manager when the user
chooses "Remember on this PC". Keys are never written to Prism's own files,
logs or history, and never sent anywhere except the provider they belong to."""
import threading

SERVICE = "SiriusX Prism"


class KeyStore:
    def __init__(self, *, backend=None):
        self._memory: dict[str, str] = {}
        self._lock = threading.Lock()
        self._backend = backend
        if backend is None:
            try:
                import keyring  # noqa: PLC0415
                from keyring.backends import fail  # noqa: PLC0415
                if not isinstance(keyring.get_keyring(), fail.Keyring):
                    self._backend = keyring
            except Exception:  # noqa: BLE001 - keyring is optional
                self._backend = None

    @property
    def can_remember(self) -> bool:
        return self._backend is not None

    def get(self, provider: str) -> str | None:
        with self._lock:
            if provider in self._memory:
                return self._memory[provider]
        if self._backend is None:
            return None
        try:
            value = self._backend.get_password(SERVICE, provider)
        except Exception:  # noqa: BLE001 - treat an unreadable vault as empty
            return None
        if value:
            with self._lock:
                self._memory[provider] = value
        return value or None

    def set(self, provider: str, key: str, *, remember: bool) -> bool:
        """Returns True when the key was also saved to the OS vault."""
        with self._lock:
            self._memory[provider] = key
        saved = False
        if self._backend is not None:
            try:
                if remember:
                    self._backend.set_password(SERVICE, provider, key)
                    saved = True
                else:
                    self._forget_vault(provider)
            except Exception:  # noqa: BLE001
                saved = False
        return saved

    def _forget_vault(self, provider):
        try:
            self._backend.delete_password(SERVICE, provider)
        except Exception:  # noqa: BLE001 - nothing stored is fine
            pass

    def delete(self, provider: str) -> None:
        with self._lock:
            self._memory.pop(provider, None)
        if self._backend is not None:
            self._forget_vault(provider)

    def has(self, provider: str) -> bool:
        return self.get(provider) is not None

    @staticmethod
    def mask(key: str | None) -> str:
        if not key:
            return ""
        return "•" * 8 + key[-4:] if len(key) > 8 else "•" * len(key)
