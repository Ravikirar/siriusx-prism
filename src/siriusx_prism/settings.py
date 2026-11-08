"""User settings stored as small, validated JSON. Never holds API keys."""
import json
import os
import threading
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from pathlib import Path

from . import models

LIMIT_CEILINGS = {"per_request_usd": Decimal("5"), "daily_usd": Decimal("100"),
                  "monthly_usd": Decimal("1000")}
LIFETIME_CEILING = Decimal("100000")


@dataclass
class Settings:
    onboarded: bool = False
    default_provider: str = "GEMINI"
    models: dict = field(default_factory=lambda: {"GEMINI": "gemini-3.8-flash",
                                                  "INCEPTION": "mercury-3"})
    per_request_usd: str = "0.05"
    daily_usd: str = "1.00"
    monthly_usd: str = "10.00"
    lifetime_usd: str = ""          # optional total limit; "" means no total limit
    optimize: bool = True
    optimization_paused_models: list = field(default_factory=list)
    save_transcripts: bool = False
    max_output_tokens: int = 1024
    temperature: float = 0.4
    system_prompt: str = ""
    check_updates: bool = True
    remember_keys: bool = True
    price_overrides: dict = field(default_factory=dict)

    def money(self, name) -> Decimal:
        return Decimal(getattr(self, name))

    def lifetime(self) -> Decimal | None:
        return Decimal(self.lifetime_usd) if self.lifetime_usd else None


def _valid_money(value, ceiling):
    try:
        number = Decimal(str(value))
    except ArithmeticError:
        return None
    if not number.is_finite() or number <= 0 or number > ceiling:
        return None
    text = f"{number.quantize(Decimal('0.0001')):f}".rstrip("0")
    return text + "00" if text.endswith(".") else text


def clean(raw: dict, base: Settings | None = None) -> Settings:
    """Accept only known fields with valid values; anything else keeps its default."""
    result = Settings(**asdict(base)) if base else Settings()
    if type(raw) is not dict:
        return result
    if type(raw.get("onboarded")) is bool:
        result.onboarded = raw["onboarded"]
    if raw.get("default_provider") in models.PROVIDERS:
        result.default_provider = raw["default_provider"]
    chosen = raw.get("models")
    if type(chosen) is dict:
        for provider, model_id in chosen.items():
            if provider in models.PROVIDERS and type(model_id) is str and models.find(provider, model_id):
                result.models[provider] = model_id
    for name, ceiling in LIMIT_CEILINGS.items():
        if name in raw:
            value = _valid_money(raw[name], ceiling)
            if value is not None:
                setattr(result, name, value)
    if "lifetime_usd" in raw:
        if raw["lifetime_usd"] in ("", None):
            result.lifetime_usd = ""
        else:
            value = _valid_money(raw["lifetime_usd"], LIFETIME_CEILING)
            if value is not None:
                result.lifetime_usd = value
    for name in ("optimize", "save_transcripts", "check_updates", "remember_keys"):
        if type(raw.get(name)) is bool:
            setattr(result, name, raw[name])
    paused = raw.get("optimization_paused_models")
    if type(paused) is list:
        result.optimization_paused_models = sorted({p for p in paused if type(p) is str and len(p) < 100})
    tokens = raw.get("max_output_tokens")
    if type(tokens) is int and 16 <= tokens <= 65536:
        result.max_output_tokens = tokens
    temperature = raw.get("temperature")
    if type(temperature) in (int, float) and 0 <= temperature <= 2:
        result.temperature = round(float(temperature), 2)
    system = raw.get("system_prompt")
    if type(system) is str and len(system) <= 8000:
        result.system_prompt = system
    overrides = raw.get("price_overrides")
    if type(overrides) is dict:
        kept = {}
        for key, value in overrides.items():
            if type(key) is not str or "/" not in key:
                continue
            provider, model_id = key.split("/", 1)
            profile = models.find(provider, model_id)
            if profile and value and models.with_override(profile, value) is not profile:
                kept[key] = {k: str(value[k]) for k in ("input", "cached_input", "output")}
        result.price_overrides = kept
    # Daily cannot exceed monthly; a request cannot exceed daily.
    if result.money("daily_usd") > result.money("monthly_usd"):
        result.daily_usd = result.monthly_usd
    if result.money("per_request_usd") > result.money("daily_usd"):
        result.per_request_usd = result.daily_usd
    return result


class SettingsStore:
    def __init__(self, root: Path):
        self.path = Path(root) / "settings.json"
        self._lock = threading.Lock()

    def load(self) -> Settings:
        with self._lock:
            try:
                if self.path.stat().st_size > 256_000:
                    return Settings()
                return clean(json.loads(self.path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                return Settings()

    def save(self, settings: Settings) -> Settings:
        settings = clean(asdict(settings))
        with self._lock:
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")
            os.replace(temp, self.path)
        return settings

    def update(self, changes: dict) -> Settings:
        current = self.load()
        merged = asdict(current)
        if type(changes) is dict:
            merged.update(changes)
        return self.save(clean(merged, current))
