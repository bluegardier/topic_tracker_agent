from typing import TypedDict
from unittest.mock import Base
from pydantic import BaseModel

class StoryUpdate(BaseModel):
    pass

class TopicSpec(BaseModel):
    messages: str
    
