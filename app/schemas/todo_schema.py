# Todo schema

class TodoSchema:
    pass
# AUTO PATCH:
# Instruction: Modify schemas to ensure they align with the model's requirements. (based on changes in app/models/todo_model.py)
# Action: 

```python
from pydantic import BaseModel

class TodoSchema(BaseModel):
    id: int
    task: str
    completed: bool = False
```