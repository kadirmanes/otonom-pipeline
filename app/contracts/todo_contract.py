# Todo contract

class TodoContract:
    pass
# AUTO PATCH:
# Instruction: Review and update contract_data accordingly. (based on changes in app/models/todo_model.py)
# Action: 

```python
class TodoContract:
    contract_data = {
        "id": {"type": "integer", "required": True},
        "task": {"type": "string", "required": True},
        "completed": {"type": "boolean", "required": False}
    }
```

This snippet includes a `contract_data` dictionary within the `TodoContract` class, which outlines the expected fields and their types based on typical attributes in a todo model. Adjustments may be necessary if the actual model has additional or different fields.