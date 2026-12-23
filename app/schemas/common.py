from pydantic import BaseModel, ConfigDict


class PageInfo(BaseModel):
    page: int
    page_size: int
    total: int
    pages: int


class PageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)