"""Merchant identity is data; it never changes application security instructions."""
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_PROFILE_PATH = Path(__file__).with_name('data') / 'merchant.json'


class MerchantProfile(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    business_name: str = Field(default='the business', min_length=1, max_length=100)
    assistant_name: str = Field(default='Support assistant', min_length=1, max_length=80)
    description: str = Field(default='', max_length=500)


def load_profile(path: Path) -> dict:
    if not path.exists():
        return MerchantProfile().model_dump()
    with path.open('rb') as file:
        raw = file.read(4097)
    if len(raw) > 4096:
        raise ValueError('Profile too large')
    return MerchantProfile.model_validate(json.loads(raw)).model_dump()
