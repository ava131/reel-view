import re
from urllib.parse import urlsplit
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, field_validator, model_validator

Status = Literal['detected', 'not_detected', 'uncertain']
Label = Annotated[str, Field(min_length=1, max_length=120)]
Ref = Annotated[str, Field(pattern=r'^ref_[0-9a-f]{32}$')]


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, strict=True)


class Photo(Strict):
    url: str = Field(max_length=1800)
    title: str = Field(default='', max_length=200)

    @field_validator('url')
    @classmethod
    def public_image(cls, value):
        u = urlsplit(value)
        host = u.hostname or ''
        if (u.scheme != 'https' or u.netloc.lower() != host or
                not re.fullmatch(r'(?:[a-z0-9-]+\.)+[a-z]{2,24}', host) or
                host.endswith(('.local', '.localhost', '.internal', '.home', '.lan', '.invalid')) or
                not u.path.strip('/') or u.fragment or '\\' in value or
                re.search(r'\s|[\x00-\x1f]', value) or
                re.search(r'(?i)(?:^|&)(?:signature|access_token|token|x-oss-signature|x-amz-signature)=',u.query)):
            raise ValueError('需要公开 HTTPS 图片地址')
        return value


class Landmark(Strict):
    id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,48}$')
    name: Label
    location: str = Field(default='', max_length=160)
    aliases: list[Label] = Field(default_factory=list, max_length=12)
    visual_criteria: str = Field(default='', max_length=600)
    online_photos: list[Photo] = Field(default_factory=list, max_length=3)
    reference_ids: list[Ref] = Field(default_factory=list, max_length=5)


class Metadata(Strict):
    provider: Literal['gemini', 'qwen', 'mock'] | None = None
    source_url: str = Field(default='', max_length=1024)
    landmarks: list[Landmark] = Field(min_length=1, max_length=10)
    sampling_fps: Literal[5, 10] = 5

    @field_validator('source_url')
    @classmethod
    def url(cls, v):
        if v:
            url = TypeAdapter(HttpUrl).validate_python(v)
            if url.scheme != 'https' or url.username or url.password:
                raise ValueError('请填写 HTTPS 来源链接')
        return v

    @model_validator(mode='after')
    def distinct(self):
        if len({l.id for l in self.landmarks}) != len(self.landmarks):
            raise ValueError('景点 ID 重复')
        return self


class Comparison(Strict):
    photos: dict[str, list[Photo]] = Field(min_length=1, max_length=10)

    @field_validator('photos')
    @classmethod
    def limited(cls, groups):
        if not any(groups.values()) or any(len(pics) > 3 for pics in groups.values()):
            raise ValueError('请选择网络参考图，每个景点最多三张')
        return groups


class Review(Strict):
    landmark_id: str
    decision: Status
    note: str = Field(default='', max_length=1000)


class Finding(Strict):
    landmark_id: str
    status: Status
    confidence_level: Literal['low', 'medium', 'high']
    frame_ids: list[str] = Field(max_length=16)
    reason: str = Field(min_length=1, max_length=800)


class Response(Strict):
    findings: list[Finding] = Field(min_length=1, max_length=10)
